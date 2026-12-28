<?php
/**
 * Front controller. Every public page is a template under src/pages and is
 * selected with the "page" parameter (see the rewrite rules in .htaccess).
 */

if (defined('APP_ROOT')) {
    return;
}

require_once dirname(__DIR__) . '/src/bootstrap.php';

set_include_path(APP_ROOT . '/src/pages');

$page = isset($_GET['page']) && $_GET['page'] !== '' ? $_GET['page'] : 'home';

// Defaults a page template can override before the layout is rendered.
$meta = array(
    'title'       => '',
    'description' => arr($company, 'description', ''),
    'robots'      => 'index, follow',
    'layout'      => true,
    'body_class'  => '',
);

// Templates are addressed without their extension. Static fragments exported
// from the old CMS (.html, .inc) are passed through as they are.
$view = is_file($page) ? $page : $page . '.php';

ob_start();
if ((include $view) === false) {
    not_found();
}
$content = ob_get_clean();

if (!$meta['layout']) {
    echo $content;
    return;
}

include APP_ROOT . '/src/templates/layout.php';
