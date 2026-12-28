# Test image for the customer portal: PHP 7.4 under Apache with mod_php, as on the range's web tier.
# Build context is apps/portal:  docker build -f tests/Dockerfile -t bwtest-portal-web .
FROM php:7.4-apache

# The Debian 11 security pocket is no longer consistent on the mirrors, so fall back to the main pocket,
# then to a dated snapshot, if the default sources cannot satisfy the install.
RUN set -eu; \
    install_packages() { apt-get update && apt-get install -y --no-install-recommends libpq-dev iputils-ping; }; \
    install_packages \
    || { echo 'deb http://deb.debian.org/debian bullseye main' > /etc/apt/sources.list; install_packages; } \
    || { echo 'deb [check-valid-until=no] http://snapshot.debian.org/archive/debian/20240801T000000Z bullseye main' > /etc/apt/sources.list; install_packages; }; \
    docker-php-ext-install pgsql pdo_pgsql; \
    rm -rf /var/lib/apt/lists/*

RUN set -eux; \
    a2enmod rewrite headers; \
    sed -ri 's!/var/www/html!/var/www/portal/public!g' /etc/apache2/sites-available/000-default.conf; \
    printf '<Directory /var/www/portal/public>\n    Options FollowSymLinks\n    AllowOverride All\n    Require all granted\n</Directory>\n' \
        > /etc/apache2/conf-available/portal.conf; \
    a2enconf portal; \
    cp /usr/local/etc/php/php.ini-production /usr/local/etc/php/php.ini

COPY . /var/www/portal

RUN set -eux; \
    rm -rf /var/www/portal/tests /var/www/portal/VULNERABILITIES.md; \
    mkdir -p /var/www/portal/storage/logs /var/www/portal/storage/backups /var/www/portal/storage/cache \
             /var/www/portal/storage/sessions /var/www/portal/public/uploads /etc/battleworld; \
    chown -R www-data:www-data /var/www/portal/storage /var/www/portal/public/uploads
