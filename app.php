<?php
use Symfony\Component\HttpFoundation\{JsonResponse, Request, RequestStack};
use Symfony\Component\HttpKernel\Controller\ControllerResolver;
use Symfony\Component\HttpKernel\EventListener\RouterListener;
use Symfony\Component\EventDispatcher\EventDispatcher;
use Symfony\Component\HttpKernel\HttpKernel;
use Symfony\Component\Routing\{Route, RouteCollection, RequestContext};
use Symfony\Component\Routing\Matcher\UrlMatcher;

require __DIR__.'/vendor/autoload.php';

function feed(): JsonResponse {
    $rows = [];
    for ($i = 1; $i <= 50; ++$i) {
        $rows[] = ['id'=>$i, 'title'=>"Post $i", 'author'=>['id'=>$i%10, 'name'=>'User '.($i%10)]];
    }
    return new JsonResponse($rows);
}

function cpuWork(): JsonResponse {
    $x = 42;
    for ($i = 0; $i < 20000; ++$i) {
        $x = ($x * 1664525 + 1013904223) & 0xffffffff;
    }
    return new JsonResponse(['value'=>$x]);
}

function sqlWork(): JsonResponse {
    static $db;
    $db ??= new SQLite3(__DIR__.'/build/posts.db', SQLITE3_OPEN_READONLY);
    $result = $db->query('SELECT id,title,author FROM posts WHERE id BETWEEN 5001 AND 5050 ORDER BY id');
    $rows = [];
    while ($row = $result->fetchArray(SQLITE3_ASSOC)) $rows[] = $row;
    return new JsonResponse($rows);
}

$routes = new RouteCollection();
$routes->add('cpu', new Route('/cpu', ['_controller'=>'cpuWork']));
$routes->add('sql', new Route('/sql', ['_controller'=>'sqlWork']));
$routes->add('feed', new Route('/feed', ['_controller'=>'feed']));
$stack = new RequestStack();
$dispatcher = new EventDispatcher();
$dispatcher->addSubscriber(new RouterListener(new UrlMatcher($routes, new RequestContext()), $stack, debug:false));
$kernel = new HttpKernel($dispatcher, new ControllerResolver(), $stack);
$handle = static fn(string $path) => $kernel->handle(Request::create($path), catch:false)->getContent();

if (PHP_SAPI === 'fpm-fcgi') {
    echo $handle($_SERVER['REQUEST_URI']);
} elseif ($argv[1] === 'rr') {
    $factory = new Nyholm\Psr7\Factory\Psr17Factory();
    $worker = new Spiral\RoadRunner\Http\PSR7Worker(Spiral\RoadRunner\Worker::create(), $factory, $factory, $factory);
    while ($req = $worker->waitRequest()) {
        $worker->respond(new Nyholm\Psr7\Response(200, [], $handle($req->getUri()->getPath())));
    }
} else {
    echo $handle('/feed');
}
