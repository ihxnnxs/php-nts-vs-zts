#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/build"
for mode in nts zts; do (
    cd "$mode"
    bin=$PWD/sdk/usr/local/bin
    if [[ ! -x $bin/phpize ]]; then
        make install-build install-headers install-programs INSTALL_ROOT="$PWD/sdk"
        sed -i "s|/usr/local|$PWD/sdk/usr/local|g" "$bin/phpize" "$bin/php-config"
    fi
    mkdir -p sqlite
    cp -r ext/sqlite3/. sqlite/
    cd sqlite
    cp config0.m4 config.m4
    "$bin/phpize"
    CFLAGS="-O2 -g0" ./configure --with-php-config="$bin/php-config" --with-sqlite3
    make -j2
    ../sapi/cli/php -n -d extension="$PWD/modules/sqlite3.so" -r 'echo SQLite3::version()["versionString"],"\n";'
); done
