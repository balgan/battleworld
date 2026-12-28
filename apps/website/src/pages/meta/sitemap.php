<?php
$meta['layout'] = false;
header('Content-Type: application/xml; charset=utf-8');

$today = site_today();
$urls = array(
    array('/', $today, 'weekly', '1.0'),
    array('/about', date_days_ago(40), 'monthly', '0.8'),
    array('/services', date_days_ago(26), 'monthly', '0.9'),
    array('/team', date_days_ago(33), 'monthly', '0.6'),
    array('/news', $today, 'weekly', '0.7'),
    array('/careers', date_days_ago(5), 'weekly', '0.7'),
    array('/locations', date_days_ago(61), 'monthly', '0.7'),
    array('/contact', date_days_ago(61), 'yearly', '0.6'),
    array('/faq', date_days_ago(47), 'monthly', '0.5'),
    array('/security', date_days_ago(64), 'yearly', '0.3'),
    array('/privacy', date_days_ago(118), 'yearly', '0.3'),
    array('/terms', date_days_ago(287), 'yearly', '0.3'),
);
foreach (services_all() as $s) {
    $urls[] = array($s['url'], date_days_ago(26), 'monthly', '0.8');
}
foreach (news_all() as $n) {
    $urls[] = array($n['url'], $n['date'], 'yearly', '0.5');
}
foreach (jobs_all() as $j) {
    $urls[] = array($j['url'], $j['posted'], 'weekly', '0.6');
}

echo '<?xml version="1.0" encoding="UTF-8"?>' . "\n";
echo '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">' . "\n";
foreach ($urls as $u) {
    echo '  <url><loc>' . e(abs_url($u[0])) . '</loc><lastmod>' . $u[1] . '</lastmod><changefreq>' . $u[2] . '</changefreq><priority>' . $u[3] . '</priority></url>' . "\n";
}
echo '</urlset>' . "\n";
