<?php
/**
 * General template helpers.
 */

function e($value)
{
    return htmlspecialchars((string) $value, ENT_QUOTES, 'UTF-8');
}

/** Dotted-path array lookup: arr($company, 'hq.city', ''). */
function arr($array, $path, $default = null)
{
    foreach (explode('.', $path) as $key) {
        if (!is_array($array) || !array_key_exists($key, $array)) {
            return $default;
        }
        $array = $array[$key];
    }
    return $array;
}

function slugify($text)
{
    $text = (string) $text;
    if (function_exists('iconv')) {
        $ascii = @iconv('UTF-8', 'ASCII//TRANSLIT//IGNORE', $text);
        if ($ascii !== false) {
            $text = $ascii;
        }
    }
    $text = strtolower($text);
    $text = preg_replace('/[^a-z0-9]+/', '-', $text);
    return trim($text, '-');
}

function excerpt($text, $length = 160)
{
    $text = trim((string) $text);
    if (strlen($text) <= $length) {
        return $text;
    }
    $cut = substr($text, 0, $length);
    $space = strrpos($cut, ' ');
    if ($space !== false && $space > $length * 0.6) {
        $cut = substr($cut, 0, $space);
    }
    return rtrim($cut, " ,;:.") . '...';
}

function tel_href($phone)
{
    $digits = preg_replace('/\D+/', '', (string) $phone);
    if (strlen($digits) === 10) {
        $digits = '1' . $digits;
    }
    return 'tel:+' . $digits;
}

function client_ip()
{
    if (!empty($_SERVER['HTTP_X_FORWARDED_FOR'])) {
        $parts = explode(',', $_SERVER['HTTP_X_FORWARDED_FOR']);
        return trim($parts[0]);
    }
    return isset($_SERVER['REMOTE_ADDR']) ? $_SERVER['REMOTE_ADDR'] : '';
}

function current_path()
{
    $uri = isset($_SERVER['REQUEST_URI']) ? $_SERVER['REQUEST_URI'] : '/';
    $path = parse_url($uri, PHP_URL_PATH);
    return $path ? $path : '/';
}

function abs_url($path = '/')
{
    return BASE_URL . '/' . ltrim($path, '/');
}

function is_post()
{
    return isset($_SERVER['REQUEST_METHOD']) && $_SERVER['REQUEST_METHOD'] === 'POST';
}

// ---------------------------------------------------------------------------
// Dates. All published dates are relative to the content date in the site data
// so that a freshly published site never shows articles from the future.
// ---------------------------------------------------------------------------

function site_today()
{
    global $company;
    $today = arr($company, 'today', '');
    return preg_match('/^\d{4}-\d{2}-\d{2}$/', (string) $today) ? $today : date('Y-m-d');
}

function site_year()
{
    global $company;
    return (int) arr($company, 'year', substr(site_today(), 0, 4));
}

function date_days_ago($days)
{
    return date('Y-m-d', strtotime(site_today() . ' -' . (int) $days . ' days'));
}

function fmt_date($ymd, $format = 'F j, Y')
{
    return date($format, strtotime($ymd));
}

// ---------------------------------------------------------------------------
// Content accessors
// ---------------------------------------------------------------------------

function services_all()
{
    global $profile;
    static $items = null;
    if ($items === null) {
        $items = array();
        foreach ((array) arr($profile, 'services', array()) as $s) {
            if (empty($s['slug'])) {
                $s['slug'] = slugify(arr($s, 'name', 'service'));
            }
            $s['url'] = '/services/' . $s['slug'];
            $items[] = $s;
        }
    }
    return $items;
}

function news_all()
{
    global $profile;
    static $items = null;
    if ($items === null) {
        $items = array();
        $seen = array();
        foreach ((array) arr($profile, 'news', array()) as $n) {
            $slug = slugify(arr($n, 'title', 'news'));
            if ($slug === '' || isset($seen[$slug])) {
                $slug = trim($slug . '-' . (count($items) + 1), '-');
            }
            $seen[$slug] = true;
            $n['slug'] = $slug;
            $n['url']  = '/news/' . $slug;
            $n['date'] = date_days_ago(arr($n, 'days_ago', 0));
            $n['body'] = (array) arr($n, 'body', array());
            $items[] = $n;
        }
        usort($items, function ($a, $b) {
            return strcmp($b['date'], $a['date']);
        });
    }
    return $items;
}

function jobs_all()
{
    global $profile;
    static $items = null;
    if ($items === null) {
        $items = array();
        $seen = array();
        foreach ((array) arr($profile, 'jobs', array()) as $i => $j) {
            $slug = slugify(arr($j, 'title', 'role'));
            if ($slug === '' || isset($seen[$slug])) {
                $slug = trim($slug . '-' . ($i + 1), '-');
            }
            $seen[$slug] = true;
            $j['slug']   = $slug;
            $j['url']    = '/careers/' . $slug;
            $j['posted'] = date_days_ago(5 + $i * 8 + (crc32($slug) % 5));
            $j['ref']    = sprintf('R-%04d', 1000 + (crc32($slug) % 8999));
            $items[] = $j;
        }
    }
    return $items;
}

function find_by_slug($items, $slug)
{
    foreach ($items as $item) {
        if ($item['slug'] === $slug) {
            return $item;
        }
    }
    return null;
}

function people_executives()
{
    global $employees;
    $out = array();
    foreach ($employees as $p) {
        if (!empty($p['is_executive'])) {
            $out[] = $p;
        }
    }
    return $out;
}

function people_public()
{
    global $employees;
    $out = array();
    foreach ($employees as $p) {
        if (!empty($p['public']) && empty($p['is_executive'])) {
            $out[] = $p;
        }
    }
    return $out;
}

function person_by_id($id)
{
    global $employees;
    foreach ($employees as $p) {
        if (isset($p['id']) && $p['id'] == $id) {
            return $p;
        }
    }
    return null;
}

/** Headquarters first, then branch offices, in one normalised list. */
function offices_all()
{
    global $company;
    $hq = (array) arr($company, 'hq', array());
    $list = array(array(
        'name'   => 'Headquarters',
        'street' => arr($hq, 'street', ''),
        'city'   => arr($hq, 'city', ''),
        'state'  => arr($hq, 'state', ''),
        'zip'    => arr($hq, 'zip', ''),
        'phone'  => arr($hq, 'phone', ''),
        'is_hq'  => true,
    ));
    foreach ((array) arr($company, 'offices', array()) as $o) {
        $list[] = array(
            'name'   => arr($o, 'name', arr($o, 'city', 'Office')),
            'street' => arr($o, 'street', ''),
            'city'   => arr($o, 'city', ''),
            'state'  => arr($o, 'state', ''),
            'zip'    => arr($o, 'zip', ''),
            'phone'  => arr($o, 'phone', ''),
            'is_hq'  => false,
        );
    }
    return $list;
}

function office_line($office)
{
    $line = trim($office['city'] . ', ' . $office['state'] . ' ' . $office['zip']);
    return trim($line, ', ');
}

function customer_word($plural = false)
{
    global $profile;
    $word = arr($profile, $plural ? 'portal.customer.plural' : 'portal.customer.singular', '');
    return $word !== '' ? $word : ($plural ? 'customers' : 'customer');
}

function portal_name()
{
    global $profile;
    return arr($profile, 'portal.name', 'Customer Portal');
}

function portal_url()
{
    global $company;
    return arr($company, 'urls.portal', '#');
}

function state_name($code)
{
    static $states = array(
        'AL' => 'Alabama', 'AK' => 'Alaska', 'AZ' => 'Arizona', 'AR' => 'Arkansas', 'CA' => 'California',
        'CO' => 'Colorado', 'CT' => 'Connecticut', 'DE' => 'Delaware', 'DC' => 'the District of Columbia',
        'FL' => 'Florida', 'GA' => 'Georgia', 'HI' => 'Hawaii', 'ID' => 'Idaho', 'IL' => 'Illinois',
        'IN' => 'Indiana', 'IA' => 'Iowa', 'KS' => 'Kansas', 'KY' => 'Kentucky', 'LA' => 'Louisiana',
        'ME' => 'Maine', 'MD' => 'Maryland', 'MA' => 'Massachusetts', 'MI' => 'Michigan', 'MN' => 'Minnesota',
        'MS' => 'Mississippi', 'MO' => 'Missouri', 'MT' => 'Montana', 'NE' => 'Nebraska', 'NV' => 'Nevada',
        'NH' => 'New Hampshire', 'NJ' => 'New Jersey', 'NM' => 'New Mexico', 'NY' => 'New York',
        'NC' => 'North Carolina', 'ND' => 'North Dakota', 'OH' => 'Ohio', 'OK' => 'Oklahoma', 'OR' => 'Oregon',
        'PA' => 'Pennsylvania', 'RI' => 'Rhode Island', 'SC' => 'South Carolina', 'SD' => 'South Dakota',
        'TN' => 'Tennessee', 'TX' => 'Texas', 'UT' => 'Utah', 'VT' => 'Vermont', 'VA' => 'Virginia',
        'WA' => 'Washington', 'WV' => 'West Virginia', 'WI' => 'Wisconsin', 'WY' => 'Wyoming',
    );
    $code = strtoupper((string) $code);
    return isset($states[$code]) ? $states[$code] : $code;
}

/** "A, B and C" */
function human_list($items)
{
    $items = array_values(array_filter((array) $items, 'strlen'));
    $n = count($items);
    if ($n === 0) {
        return '';
    }
    if ($n === 1) {
        return $items[0];
    }
    return implode(', ', array_slice($items, 0, $n - 1)) . ' and ' . $items[$n - 1];
}

// ---------------------------------------------------------------------------
// Page furniture
// ---------------------------------------------------------------------------

function breadcrumbs($crumbs)
{
    if (!$crumbs) {
        return;
    }
    echo '<nav class="breadcrumb" aria-label="Breadcrumb"><ol>';
    echo '<li><a href="/">Home</a></li>';
    $last = count($crumbs) - 1;
    foreach (array_values($crumbs) as $i => $crumb) {
        $label = e($crumb[0]);
        if ($i === $last || empty($crumb[1])) {
            echo '<li aria-current="page">' . $label . '</li>';
        } else {
            echo '<li><a href="' . e($crumb[1]) . '">' . $label . '</a></li>';
        }
    }
    echo '</ol></nav>';
}

function page_hero($title, $lead = '', $crumbs = array(), $eyebrow = '')
{
    global $theme;
    echo '<section class="page-hero">';
    echo '<div class="page-hero__bg" aria-hidden="true">' . hero_pattern($theme['hero_pattern'], 'ph') . '</div>';
    echo '<div class="container page-hero__inner">';
    breadcrumbs($crumbs);
    if ($eyebrow !== '') {
        echo '<p class="eyebrow">' . e($eyebrow) . '</p>';
    }
    echo '<h1>' . e($title) . '</h1>';
    if ($lead !== '') {
        echo '<p class="lead">' . e($lead) . '</p>';
    }
    echo '</div></section>';
}

function section_head($eyebrow, $title, $lead = '', $class = '')
{
    echo '<header class="section-head ' . e($class) . '">';
    if ($eyebrow !== '') {
        echo '<p class="eyebrow">' . e($eyebrow) . '</p>';
    }
    echo '<h2>' . e($title) . '</h2>';
    if ($lead !== '') {
        echo '<p class="section-head__lead">' . e($lead) . '</p>';
    }
    echo '</header>';
}

function not_found()
{
    include APP_ROOT . '/src/pages/404.php';
    return true;
}

function redirect($to)
{
    header('Location: ' . $to);
    exit;
}

/** Send a short notification to the web team mailbox. */
function notify_admin($subject, $body)
{
    global $config;
    if (empty($config['mail']['enabled'])) {
        return false;
    }
    $headers = 'From: ' . $config['mail']['from'] . "\r\n" . 'X-Mailer: website';
    return @mail($config['mail']['notify_to'], $subject, $body, $headers);
}
