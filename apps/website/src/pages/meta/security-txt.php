<?php
$meta['layout'] = false;
header('Content-Type: text/plain; charset=utf-8');

$expires = date('Y-m-d', strtotime(site_today() . ' +1 year')) . 'T00:00:00.000Z';
?>
# <?php echo arr($company, 'name', ''); ?> security contact
# Please read our disclosure policy before testing.

Contact: mailto:<?php echo arr($company, 'emails.security', ''); ?>

Expires: <?php echo $expires; ?>

Preferred-Languages: en
Canonical: <?php echo abs_url('/.well-known/security.txt'); ?>

Policy: <?php echo abs_url('/security'); ?>

Hiring: <?php echo abs_url('/careers'); ?>

