<?php
$q = isset($_GET['q']) ? trim($_GET['q']) : '';

$meta['title'] = $q !== '' ? 'Search: ' . $q : 'Search';
$meta['robots'] = 'noindex, follow';

// Build a small in-memory index of everything published on the site.
$index = array();
foreach (services_all() as $s) {
    $index[] = array('Service', $s['name'], $s['url'], arr($s, 'summary', '') . ' ' . arr($s, 'description', ''));
}
foreach (news_all() as $n) {
    $index[] = array('News', $n['title'], $n['url'], arr($n, 'summary', '') . ' ' . implode(' ', $n['body']));
}
foreach (jobs_all() as $j) {
    $index[] = array('Careers', $j['title'], $j['url'], arr($j, 'summary', '') . ' ' . arr($j, 'department', '') . ' ' . arr($j, 'location', ''));
}
foreach ((array) arr($profile, 'faq', array()) as $f) {
    $index[] = array('Help', arr($f, 'q', ''), '/faq', arr($f, 'a', ''));
}
foreach (array_merge(people_executives(), people_public()) as $p) {
    $index[] = array('People', $p['name'], '/team#' . slugify($p['name']), $p['title'] . '. ' . arr($p, 'bio', ''));
}
foreach (offices_all() as $o) {
    $index[] = array('Location', $o['is_hq'] ? 'Headquarters' : $o['name'], '/locations', trim($o['street'] . ', ' . office_line($o) . ' ' . $o['phone']));
}
$index[] = array('Page', 'About ' . $company['name'], '/about', implode(' ', (array) arr($company, 'about_long', array())) . ' ' . arr($company, 'mission', ''));
$index[] = array('Page', 'Contact us', '/contact', 'Phone, email and address for ' . $company['name'] . '. Send us a message online.');
$index[] = array('Page', 'Privacy policy', '/privacy', 'How we collect, use and protect personal information. Cookies, your rights and how to contact our privacy office.');
$index[] = array('Page', 'Terms of use', '/terms', 'The terms that apply when you use this website.');
$index[] = array('Page', 'Security', '/security', 'How we protect information and how to report a security vulnerability. Responsible disclosure policy.');
$index[] = array('Page', portal_name(), portal_url(), arr($profile, 'portal.login_blurb', 'Sign in to your account.'));

$results = array();
$terms = array();
if ($q !== '') {
    $terms = array_filter(preg_split('/\s+/', strtolower($q)), function ($t) {
        return strlen($t) > 1;
    });
    foreach ($index as $entry) {
        $score = 0;
        $title = strtolower($entry[1]);
        $text  = strtolower($entry[3]);
        foreach ($terms as $term) {
            if (strpos($title, $term) !== false) {
                $score += 5;
            }
            $score += min(3, substr_count($text, $term));
        }
        if ($score > 0) {
            $entry[] = $score;
            $results[] = $entry;
        }
    }
    usort($results, function ($a, $b) {
        return $b[4] - $a[4];
    });
    $results = array_slice($results, 0, $config['search']['max_results']);
}

$snippet = function ($text) use ($terms) {
    $text = trim($text);
    $pos = false;
    foreach ($terms as $term) {
        $pos = stripos($text, $term);
        if ($pos !== false) {
            break;
        }
    }
    $start = $pos !== false && $pos > 80 ? $pos - 60 : 0;
    $out = e(($start > 0 ? '...' : '') . excerpt(substr($text, $start), 210));
    foreach ($terms as $term) {
        $out = preg_replace('/(' . preg_quote(e($term), '/') . ')/i', '<mark>$1</mark>', $out);
    }
    return $out;
};
?>

<section class="page-hero">
  <div class="page-hero__bg" aria-hidden="true"><?php echo hero_pattern($theme['hero_pattern'], 'ph'); ?></div>
  <div class="container page-hero__inner">
    <?php breadcrumbs(array(array('Search', null))); ?>
    <?php if ($q !== '') { ?>
    <h1>Search results for "<?php echo $q; ?>"</h1>
    <p class="lead"><?php echo count($results); ?> result<?php echo count($results) === 1 ? '' : 's'; ?> found on <?php echo e($company['name']); ?>.</p>
    <?php } else { ?>
    <h1>Search</h1>
    <p class="lead">Search services, news, careers and help articles.</p>
    <?php } ?>
    <form class="search-form" action="/search" method="get" role="search">
      <label class="sr-only" for="search-q">Search</label>
      <input id="search-q" type="search" name="q" value="<?php echo e($q); ?>" placeholder="What are you looking for?" autofocus>
      <button type="submit" class="btn btn--accent"><?php echo icon('search', 'icon--sm'); ?> Search</button>
    </form>
  </div>
</section>

<section class="section">
  <div class="container container--narrow">
    <?php if ($q !== '' && !$results) { ?>
    <div class="empty">
      <?php echo icon('search'); ?>
      <h2 style="font-size:1.350rem">No results found</h2>
      <p>Check the spelling or try a more general term. You can also <a href="/contact">contact us</a> and we will help you find what you need.</p>
    </div>
    <?php } elseif ($results) { ?>
    <ol class="results">
      <?php foreach ($results as $r) { ?>
      <li>
        <span class="tag tag--muted"><?php echo e($r[0]); ?></span>
        <h2><a href="<?php echo e($r[2]); ?>"><?php echo e($r[1]); ?></a></h2>
        <p><?php echo $snippet($r[3]); ?></p>
        <cite><?php echo e(strpos($r[2], 'http') === 0 ? $r[2] : abs_url($r[2])); ?></cite>
      </li>
      <?php } ?>
    </ol>
    <?php } else { ?>
    <div class="grid grid--2">
      <a class="card" href="/services"><span class="icon-badge"><?php echo icon('briefcase'); ?></span><h3>Services</h3><p>Browse everything we offer.</p></a>
      <a class="card" href="/faq"><span class="icon-badge"><?php echo icon('info'); ?></span><h3>Help</h3><p>Answers to common questions.</p></a>
    </div>
    <?php } ?>
  </div>
</section>
