<?php
/** Shared <head> for every layout. */
?>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title><?= e(strip_tags($title)) ?> &middot; <?= e(site('profile.portal.name')) ?></title>
<meta name="robots" content="noindex, nofollow">
<meta name="generator" content="Portal <?= e(APP_VERSION) ?>">
<link rel="icon" href="data:image/svg+xml,<?= rawurlencode(logo_svg(32)) ?>">
<style><?= theme_css_vars() ?></style>
<link rel="stylesheet" href="/assets/app.css?v=<?= e(APP_BUILD) ?>">
