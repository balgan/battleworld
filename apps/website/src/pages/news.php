<?php
$meta['title'] = 'Newsroom';
$meta['description'] = 'News, announcements and press releases from ' . $company['name'] . '.';

$news = news_all();

page_hero(
    'Newsroom',
    'Announcements, press releases and updates from ' . $company['name'] . '.',
    array(array('News', null)),
    'News and media'
);
?>

<section class="section">
  <div class="container with-sidebar">
    <div class="news-list">
      <?php if (!$news) { ?>
      <div class="empty"><?php echo icon('document'); ?><p>There are no announcements at the moment. Please check back soon.</p></div>
      <?php } ?>
      <?php foreach ($news as $i => $n) { ?>
      <article class="card news-row<?php echo $i === 0 ? ' news-row--featured' : ''; ?>">
        <p class="news-row__date"><time datetime="<?php echo e($n['date']); ?>"><strong><?php echo e(fmt_date($n['date'], 'M j')); ?></strong> <?php echo e(fmt_date($n['date'], 'Y')); ?></time></p>
        <div>
          <span class="tag<?php echo $i === 0 ? ' tag--accent' : ''; ?>"><?php echo $i === 0 ? 'Latest' : 'Press release'; ?></span>
          <?php if ($i === 0) { ?>
          <h2 style="margin-top:12px"><a href="<?php echo e($n['url']); ?>"><?php echo e($n['title']); ?></a></h2>
          <?php } else { ?>
          <h3 style="margin-top:12px"><a href="<?php echo e($n['url']); ?>"><?php echo e($n['title']); ?></a></h3>
          <?php } ?>
          <p><?php echo e(arr($n, 'summary', '')); ?></p>
        </div>
      </article>
      <?php } ?>
    </div>

    <aside>
      <div class="panel">
        <h2>Media contact</h2>
        <p>Journalists and analysts can reach our communications team during business hours.</p>
        <ul class="contact-list">
          <li><?php echo icon('mail'); ?><span><strong>Email</strong><a href="mailto:<?php echo e(arr($company, 'emails.press', '')); ?>"><?php echo e(arr($company, 'emails.press', '')); ?></a></span></li>
          <li><?php echo icon('phone'); ?><span><strong>Phone</strong><a href="<?php echo e(tel_href(arr($company, 'hq.phone', ''))); ?>"><?php echo e(arr($company, 'hq.phone', '')); ?></a></span></li>
        </ul>
      </div>
      <div class="panel panel--tint">
        <h2>Press kit</h2>
        <p>Company fact sheet, leadership list and brand assets.</p>
        <ul class="download-list">
          <li><a class="download" href="/download.php?file=press-kit.pdf">
            <span class="download__icon"><?php echo icon('megaphone'); ?></span>
            <span><strong>Press kit</strong><small>PDF</small></span><?php echo icon('download'); ?></a></li>
          <li><a class="download" href="/download.php?file=company-overview.pdf">
            <span class="download__icon"><?php echo icon('document'); ?></span>
            <span><strong>Company overview</strong><small>PDF</small></span><?php echo icon('download'); ?></a></li>
        </ul>
      </div>
    </aside>
  </div>
</section>
