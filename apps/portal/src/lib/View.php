<?php
/**
 * Template rendering.
 */

function view_fragment($template, $data = array())
{
    extract($data, EXTR_SKIP);
    ob_start();
    require APP_ROOT . '/src/views/' . $template . '.php';
    return ob_get_clean();
}

/**
 * Render a template inside a layout ("app" for customers, "admin" for the back office,
 * "auth" for sign-in pages, "bare" for print views).
 */
function render($template, $data = array(), $layout = 'app')
{
    $content = view_fragment($template, $data);
    $shell = array_merge($data, array('content' => $content));
    if (!isset($shell['title'])) {
        $shell['title'] = site('profile.portal.name', 'Portal');
    }
    echo view_fragment('layout/' . $layout, $shell);
}

function fail_page($status, $title, $message, $detail = '')
{
    while (ob_get_level() > 0) {
        ob_end_clean();
    }
    http_response_code($status);
    if (strpos(request_path(), '/api/') === 0) {
        header('Content-Type: application/json');
        $body = array('error' => strtolower(str_replace(' ', '_', $title)), 'message' => $message);
        if ($detail !== '') {
            $body['detail'] = $detail;
        }
        echo json_encode($body);
        exit;
    }
    echo view_fragment('errors/error', array(
        'status' => $status,
        'title' => $title,
        'message' => $message,
        'detail' => $detail,
    ));
    exit;
}

function not_found($message = null)
{
    fail_page(404, 'Page not found', $message !== null ? $message : 'The page you are looking for does not exist or has been moved.');
}

/** SQL trace shown at the foot of the page when the debug flag is passed. */
function debug_panel()
{
    if (!APP_DEBUG || !isset($_GET['debug'])) {
        return '';
    }
    $html = '<section class="debug-panel"><header><strong>SQL trace</strong> <span>' . count(db()->queries)
        . ' statements &middot; ' . e(DB_USER . '@' . DB_HOST . '/' . DB_NAME) . ' &middot; request ' . e($GLOBALS['request_id'])
        . '</span></header><ol>';
    foreach (db()->queries as $q) {
        $html .= '<li' . ($q['ok'] ? '' : ' class="failed"') . '><code>' . e($q['sql']) . '</code>';
        if (!empty($q['params'])) {
            $html .= '<em>params: ' . e(json_encode($q['params'])) . '</em>';
        }
        if (!empty($q['error'])) {
            $html .= '<em class="err">' . e($q['error']) . '</em>';
        }
        $html .= '<span>' . e($q['ms']) . ' ms</span></li>';
    }
    return $html . '</ol></section>';
}

function icon($name, $size = 18)
{
    static $paths = array(
        'home' => '<path d="M3 10.5 12 3l9 7.5"/><path d="M5 9.5V20h5v-6h4v6h5V9.5"/>',
        'calendar' => '<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/>',
        'layers' => '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/>',
        'receipt' => '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2V3Z"/><path d="M9 8h6M9 12h6"/>',
        'folder' => '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V7Z"/>',
        'mail' => '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/>',
        'user' => '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 3.6-7 8-7s8 3 8 7"/>',
        'users' => '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6"/><path d="M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14.3c2.1.7 3.5 2.6 3.5 5.7"/>',
        'search' => '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
        'card' => '<rect x="2.5" y="5" width="19" height="14" rx="2"/><path d="M2.5 10h19M6.5 15h4"/>',
        'shield' => '<path d="M12 3 4.5 6v6c0 4.5 3.1 7.7 7.5 9 4.4-1.3 7.5-4.5 7.5-9V6L12 3Z"/><path d="m9 12 2 2 4-4"/>',
        'settings' => '<circle cx="12" cy="12" r="3"/><path d="M19 12a7 7 0 0 0-.1-1.3l2-1.5-2-3.4-2.3.9a7 7 0 0 0-2.3-1.3L14 3h-4l-.3 2.4a7 7 0 0 0-2.3 1.3l-2.3-.9-2 3.4 2 1.5A7 7 0 0 0 5 12c0 .4 0 .9.1 1.3l-2 1.5 2 3.4 2.3-.9c.7.6 1.5 1 2.3 1.3L10 21h4l.3-2.4c.8-.3 1.6-.7 2.3-1.3l2.3.9 2-3.4-2-1.5c.1-.4.1-.9.1-1.3Z"/>',
        'tool' => '<path d="M14.5 6.5a4 4 0 0 0 5 5L11 20a2.1 2.1 0 0 1-3-3l8.500-8.500Z" transform="translate(-1 -1)"/><path d="m15 5 4 4"/>',
        'list' => '<path d="M8 6h13M8 12h13M8 18h13"/><circle cx="3.5" cy="6" r="1"/><circle cx="3.5" cy="12" r="1"/><circle cx="3.5" cy="18" r="1"/>',
        'chart' => '<path d="M4 20V4M4 20h16"/><path d="M8 16v-5M12 16V8M16 16v-3"/>',
        'download' => '<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
        'upload' => '<path d="M12 16V5M7 9l5-5 5 5M5 20h14"/>',
        'logout' => '<path d="M10 4H6a2 2 0 0 0-2 2v12a2 2 0 0 0 2 2h4"/><path d="M15 8l4 4-4 4M19 12H9"/>',
        'plus' => '<path d="M12 5v14M5 12h14"/>',
        'print' => '<path d="M7 9V4h10v5"/><rect x="4" y="9" width="16" height="8" rx="2"/><path d="M7 14h10v6H7z"/>',
        'external' => '<path d="M14 5h5v5M19 5l-8 8"/><path d="M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
        'chevron' => '<path d="m9 6 6 6-6 6"/>',
        'menu' => '<path d="M4 7h16M4 12h16M4 17h16"/>',
        'lock' => '<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 0 1 8 0v3"/>',
        'clock' => '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
        'check' => '<path d="m5 12.5 4.500 4.500L19 7.500"/>',
        'alert' => '<path d="M12 4 2.500 20h19L12 4Z"/><path d="M12 10v4M12 17v.5"/>',
        'database' => '<ellipse cx="12" cy="6" rx="8" ry="3"/><path d="M4 6v6c0 1.700 3.600 3 8 3s8-1.300 8-3V6M4 12v6c0 1.700 3.600 3 8 3s8-1.300 8-3v-6"/>',
        'link' => '<path d="M10 14a4 4 0 0 0 5.700 0l3-3a4 4 0 0 0-5.700-5.700l-1 1"/><path d="M14 10a4 4 0 0 0-5.700 0l-3 3a4 4 0 0 0 5.700 5.700l1-1"/>',
        'activity' => '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
        'file' => '<path d="M7 3h7l5 5v13H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Z" transform="translate(0 0)"/><path d="M14 3v5h5"/>',
        'code' => '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.500 5l-3 14"/>',
        'eye' => '<path d="M2 12s3.600-7 10-7 10 7 10 7-3.600 7-10 7-10-7-10-7Z"/><circle cx="12" cy="12" r="3"/>',
    );
    $body = isset($paths[$name]) ? $paths[$name] : $paths['file'];
    return '<svg class="icon" width="' . (int)$size . '" height="' . (int)$size
        . '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        . $body . '</svg>';
}

/** Pager control; keeps the current filters. */
function pager_html($pg)
{
    if ($pg['total'] === 0) {
        return '';
    }
    $html = '<nav class="pager"><span class="pager-info">Showing ' . $pg['from'] . '&ndash;' . $pg['to'] . ' of '
        . number_format($pg['total']) . '</span>';
    if ($pg['pages'] > 1) {
        $html .= '<span class="pager-links">';
        $html .= $pg['page'] > 1
            ? '<a href="' . e(url_with(array('page' => $pg['page'] - 1))) . '">&lsaquo; Previous</a>'
            : '<span class="disabled">&lsaquo; Previous</span>';
        $window = array();
        for ($i = 1; $i <= $pg['pages']; $i++) {
            if ($i === 1 || $i === $pg['pages'] || abs($i - $pg['page']) <= 1) {
                $window[] = $i;
            }
        }
        $last = 0;
        foreach ($window as $i) {
            if ($i - $last > 1) {
                $html .= '<span class="gap">&hellip;</span>';
            }
            $html .= $i === $pg['page']
                ? '<span class="current">' . $i . '</span>'
                : '<a href="' . e(url_with(array('page' => $i))) . '">' . $i . '</a>';
            $last = $i;
        }
        $html .= $pg['page'] < $pg['pages']
            ? '<a href="' . e(url_with(array('page' => $pg['page'] + 1))) . '">Next &rsaquo;</a>'
            : '<span class="disabled">Next &rsaquo;</span>';
        $html .= '</span>';
    }
    return $html . '</nav>';
}

/** Sortable column header link. */
function sort_link($label, $column, $currentSort, $currentOrder)
{
    $active = $currentSort === $column;
    $next = ($active && strtolower($currentOrder) === 'asc') ? 'desc' : 'asc';
    $arrow = $active ? (strtolower($currentOrder) === 'asc' ? ' &uarr;' : ' &darr;') : '';
    return '<a class="sort' . ($active ? ' active' : '') . '" href="'
        . e(url_with(array('sort' => $column, 'order' => $next, 'page' => null))) . '">' . e($label) . $arrow . '</a>';
}

function empty_state($icon, $title, $text, $actionHtml = '')
{
    return '<div class="empty"><div class="empty-icon">' . icon($icon, 26) . '</div><h3>' . e($title) . '</h3><p>'
        . e($text) . '</p>' . $actionHtml . '</div>';
}
