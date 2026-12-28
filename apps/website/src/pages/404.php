<?php
global $meta, $company, $profile, $theme;

http_response_code(404);
$meta['title'] = 'Page not found';
$meta['robots'] = 'noindex';
?>

<section class="section notfound">
  <div class="container container--narrow">
    <p class="notfound__code" aria-hidden="true">404</p>
    <h1>We can't find that page</h1>
    <p class="lead">The page may have moved, or the address may have been typed incorrectly. Try a search, or use one of the links below.</p>
    <form class="search-form" action="/search" method="get" role="search">
      <label class="sr-only" for="nf-q">Search</label>
      <input id="nf-q" type="search" name="q" placeholder="Search <?php echo e($company['name']); ?>">
      <button type="submit" class="btn btn--primary"><?php echo icon('search', 'icon--sm'); ?> Search</button>
    </form>
    <ul class="notfound__links">
      <li><a href="/">Home</a></li>
      <li><a href="/services">Services</a></li>
      <li><a href="/locations">Locations</a></li>
      <li><a href="/careers">Careers</a></li>
      <li><a href="/contact">Contact us</a></li>
      <li><a href="<?php echo e(portal_url()); ?>"><?php echo e(portal_name()); ?></a></li>
    </ul>
  </div>
</section>
