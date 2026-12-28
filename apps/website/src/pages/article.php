<?php
$slug = isset($_GET['slug']) ? (string) $_GET['slug'] : '';
$news = news_all();
$article = find_by_slug($news, $slug);
if (!$article) {
    return not_found();
}

$meta['title'] = $article['title'];
$meta['description'] = arr($article, 'summary', '');

$index = 0;
foreach ($news as $i => $n) {
    if ($n['slug'] === $article['slug']) {
        $index = $i;
    }
}
$newer = $index > 0 ? $news[$index - 1] : null;
$older = $index < count($news) - 1 ? $news[$index + 1] : null;
$hq = (array) arr($company, 'hq', array());

$ld = array(
    '@context'      => 'https://schema.org',
    '@type'         => 'NewsArticle',
    'headline'      => $article['title'],
    'datePublished' => $article['date'],
    'description'   => arr($article, 'summary', ''),
    'publisher'     => array('@type' => 'Organization', 'name' => $company['name']),
);
?>
<script type="application/ld+json"><?php echo json_encode($ld); ?></script>

<section class="page-hero">
  <div class="page-hero__bg" aria-hidden="true"><?php echo hero_pattern($theme['hero_pattern'], 'ph'); ?></div>
  <div class="container page-hero__inner">
    <?php breadcrumbs(array(array('News', '/news'), array(excerpt($article['title'], 48), null))); ?>
    <p class="eyebrow">Press release</p>
    <h1><?php echo e($article['title']); ?></h1>
    <p class="lead"><?php echo e(arr($article, 'summary', '')); ?></p>
    <p class="page-hero__meta">
      <span><?php echo icon('calendar', 'icon--sm'); ?><time datetime="<?php echo e($article['date']); ?>"><?php echo e(fmt_date($article['date'])); ?></time></span>
      <span><?php echo icon('pin', 'icon--sm'); ?><?php echo e(arr($hq, 'city', '')); ?>, <?php echo e(arr($hq, 'state', '')); ?></span>
    </p>
  </div>
</section>

<section class="section">
  <div class="container with-sidebar">
    <article>
      <div class="prose prose--article">
        <?php foreach ($article['body'] as $paragraph) { ?>
        <p><?php echo e($paragraph); ?></p>
        <?php } ?>
      </div>

      <div class="boilerplate prose">
        <h2>About <?php echo e($company['name']); ?></h2>
        <p><?php echo e(arr($company, 'description', '')); ?> Founded in <?php echo e(arr($company, 'founded', '')); ?>, the company is headquartered in <?php echo e(arr($hq, 'city', '')); ?>, <?php echo e(state_name(arr($hq, 'state', ''))); ?>.</p>
        <p><strong>Media contact:</strong> <a href="mailto:<?php echo e(arr($company, 'emails.press', '')); ?>"><?php echo e(arr($company, 'emails.press', '')); ?></a>, <?php echo e(arr($hq, 'phone', '')); ?></p>
      </div>

      <nav class="article-nav" aria-label="More news">
        <?php if ($older) { ?>
        <a class="prev" href="<?php echo e($older['url']); ?>"><small>Previous</small><strong><?php echo e($older['title']); ?></strong></a>
        <?php } ?>
        <?php if ($newer) { ?>
        <a class="next" href="<?php echo e($newer['url']); ?>"><small>Next</small><strong><?php echo e($newer['title']); ?></strong></a>
        <?php } ?>
      </nav>
    </article>

    <aside>
      <div class="panel">
        <h2>More news</h2>
        <ul class="link-list">
          <?php foreach ($news as $n) { if ($n['slug'] === $article['slug']) { continue; } ?>
          <li><a href="<?php echo e($n['url']); ?>"><span><?php echo e($n['title']); ?><br><small style="color:var(--muted);font-weight:400"><?php echo e(fmt_date($n['date'])); ?></small></span></a></li>
          <?php } ?>
        </ul>
      </div>
      <a class="download" href="/download.php?file=press-kit.pdf">
        <span class="download__icon"><?php echo icon('megaphone'); ?></span>
        <span><strong>Press kit</strong><small>Download PDF</small></span>
        <?php echo icon('download'); ?>
      </a>
    </aside>
  </div>
</section>
