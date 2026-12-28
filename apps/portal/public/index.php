<?php
/**
 * Front controller. Every request that is not a static file lands here.
 */
require dirname(__DIR__) . '/src/bootstrap.php';
require APP_ROOT . '/src/routes.php';

dispatch();
