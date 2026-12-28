<?php
$meta['layout'] = false;
header('Content-Type: text/plain; charset=utf-8');
?>
# robots.txt for <?php echo arr($company, 'domain', 'this site'); ?>

User-agent: *
Disallow: /admin/
Disallow: /backups/
Disallow: /data/
Disallow: /staff/
Disallow: /uploads/
Disallow: /search

Sitemap: <?php echo abs_url('/sitemap.xml'); ?>

