#include <curl/curl.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>
#include <algorithm>
#include <barrier>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iostream>
#include <thread>
#include <vector>
#include <ctime>
using namespace std;
using Clock=chrono::steady_clock;
string readfile(string name) {
    ifstream f(name);
    return string(istreambuf_iterator<char>(f), {});
}
size_t receive(char *ptr,size_t size,size_t n,void *buf) {
    static_cast<string*>(buf)->append(ptr,size*n);
    return size*n;
}
void check(bool ok,const char *msg) {
    if(!ok){cerr<<msg<<endl;exit(1);}
}
void fcgi(const string &path,const string &packet,const string &expected) {
    sockaddr_un dest{};
    dest.sun_family=AF_UNIX;
    check(path.size()<sizeof(dest.sun_path),"socket path");
    strcpy(dest.sun_path,path.c_str());
    int fd=socket(AF_UNIX,SOCK_STREAM,0);
    timeval tv{10,0};
    setsockopt(fd,SOL_SOCKET,SO_RCVTIMEO,&tv,sizeof(tv));
    check(connect(fd,(sockaddr*)&dest,sizeof(dest))==0,"connect");
    check(send(fd,packet.data(),packet.size(),MSG_NOSIGNAL)==ssize_t(packet.size()),"send");
    unsigned char data[16384];
    size_t len=0;
    while(true){
        auto n=recv(fd,data+len,sizeof(data)-len,0);
        check(n>=0,"recv");
        if(!n)break;
        len+=n;
    }
    close(fd);
    string body;
    bool end=false;
    for(size_t p=0;p<len;){
        check(p+8<=len,"header");
        int type=data[p+1], n=data[p+4]*256+data[p+5],pad=data[p+6];
        check(p+8+n+pad<=len,"size");
        if(type==6)body.append((char*)data+p+8,n);
        else if(type==3)end=n==8 && !memcmp(data+p+8,"\0\0\0\0\0",5);
        else check(false,"unexpected FastCGI record");
        p+=8+n+pad;
    }
    auto pos=body.find("\r\n\r\n");
    check(end && pos!=string::npos && body.find("Status:")==string::npos &&
          body.compare(pos+4,string::npos,expected)==0,"FPM invalid response");
}
int main(int argc,char **argv){
    check(argc==6,"endpoint packet expected clients seconds");
    curl_global_init(CURL_GLOBAL_DEFAULT);
    string url=argv[1],packet=readfile(argv[2]),expected=readfile(argv[3]);
    int clients=stoi(argv[4]);
    double seconds=stod(argv[5]);
    bool http=url.starts_with("http:");
    vector<vector<int>> lat(clients);
    vector<thread> pool;
    Clock::time_point start,stop;
    barrier gate(clients,[&]() noexcept {
        start=Clock::now();
        stop=start+chrono::microseconds(llround(seconds*1e6));
    });
    auto cpu=clock();
    for(int i=0;i<clients;i++)pool.emplace_back([&,i]{
        string body;
        CURL *c=curl_easy_init();
        curl_easy_setopt(c,CURLOPT_URL,url.c_str());
        curl_easy_setopt(c,CURLOPT_PROXY,"");
        curl_easy_setopt(c,CURLOPT_NOSIGNAL,1L);
        curl_easy_setopt(c,CURLOPT_TIMEOUT,10L);
        curl_easy_setopt(c,CURLOPT_WRITEFUNCTION,receive);
        curl_easy_setopt(c,CURLOPT_WRITEDATA,&body);
        gate.arrive_and_wait();
        for(auto t=Clock::now();t<stop;t=Clock::now()){
            if(http){
                body.clear();
                auto ret=curl_easy_perform(c);
                long status=0;
                curl_easy_getinfo(c,CURLINFO_RESPONSE_CODE,&status);
                check(ret==CURLE_OK && status==200 && body==expected,"RR invalid response");
            } else fcgi(url,packet,expected);
            lat[i].push_back(chrono::duration_cast<chrono::microseconds>(Clock::now()-t).count());
        }
        curl_easy_cleanup(c);
    });
    for(auto &th:pool)th.join();
    double elapsed=chrono::duration<double>(Clock::now()-start).count();
    double cores=double(clock()-cpu)/CLOCKS_PER_SEC/elapsed;
    vector<int> all;
    for(auto &v:lat)all.insert(all.end(),v.begin(),v.end());
    sort(all.begin(),all.end());
    auto n=all.size();
    check(n>0,"no responses");
    cout.precision(10);
    cout<<"{\"count\":"<<n<<",\"seconds\":"<<elapsed<<",\"rps\":"<<n/elapsed
        <<",\"p95_us\":"<<all[(95*n-1)/100]<<",\"p99_us\":"<<all[(99*n-1)/100]
        <<",\"client_cores\":"<<cores<<"}"<<endl;
}
