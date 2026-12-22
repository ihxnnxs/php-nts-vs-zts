#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p build
cd build
src=php-8.6.1.tar.xz
test -f "$src" || curl -fsSL "https://www.php.net/distributions/$src" -o "$src"
echo "0f10e14e6ba8727db99623ec63f71db63f7057bb64553b6da5b6332673cb95dd  $src" | sha256sum -c -
build() (
  mkdir -p "$1"
  tar -xf "$src" -C "$1" --strip-components=1
  cd "$1"
  export CFLAGS="-O2 -g0"
  ./configure --disable-all --enable-cli --enable-fpm --disable-cgi --disable-phpdbg --enable-tokenizer --enable-ctype --enable-filter --enable-mbstring --enable-pcntl --enable-sockets --with-libxml --enable-xml --enable-dom --enable-simplexml --enable-xmlwriter --enable-xmlreader --enable-session --enable-posix "${@:2}" >configure.log
  make -j"${JOBS:-6}" >compile.log
  sapi/cli/php -n -v
)
if [[ ${1:-} == control ]]; then
  build control --disable-zts --enable-zend-max-execution-timers
  exit
fi
build nts --disable-zts &
a=$!
build zts --enable-zts &
b=$!
wait "$a"
wait "$b"
