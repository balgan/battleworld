<?php
$meta['title'] = 'Terms of use';
$meta['description'] = 'The terms that apply when you use the ' . $company['name'] . ' website.';

$updated = date_days_ago(287);
$legal   = arr($company, 'legal_name', $company['name']);
$hq      = (array) arr($company, 'hq', array());
$state   = state_name(arr($hq, 'state', ''));
$domain  = arr($company, 'domain', '');

$sections = array(
    'acceptance'   => 'Acceptance of these terms',
    'use'          => 'Using this website',
    'accounts'     => 'Online accounts',
    'content'      => 'Our content',
    'information'  => 'General information only',
    'links'        => 'Links to other websites',
    'disclaimer'   => 'Disclaimer',
    'liability'    => 'Limitation of liability',
    'law'          => 'Governing law',
    'changes'      => 'Changes to these terms',
    'contact'      => 'Contact',
);

page_hero(
    'Terms of use',
    'Please read these terms carefully. They apply whenever you use this website.',
    array(array('Terms of use', null)),
    'Legal'
);
?>

<section class="section">
  <div class="container with-sidebar">
    <div class="prose">
      <p class="updated"><?php echo icon('calendar', 'icon--sm'); ?>Last updated: <?php echo e(fmt_date($updated)); ?></p>

      <h2 id="acceptance">1. Acceptance of these terms</h2>
      <p>This website<?php echo $domain !== '' ? ' (' . e($domain) . ')' : ''; ?> is operated by <?php echo e($legal); ?> ("<?php echo e($company['name']); ?>", "we", "us"). By using the site you agree to these terms. If you do not agree, please do not use the site.</p>

      <h2 id="use">2. Using this website</h2>
      <p>You may use this website for lawful purposes only. You agree not to:</p>
      <ul>
        <li>attempt to gain unauthorized access to any part of the site, to other accounts or to the systems that support it;</li>
        <li>interfere with the operation of the site or place an unreasonable load on it;</li>
        <li>use automated tools to copy content from the site without our written permission;</li>
        <li>submit information that is false, unlawful or that infringes the rights of someone else.</li>
      </ul>

      <h2 id="accounts">3. Online accounts</h2>
      <p>Access to <?php echo e(portal_name()); ?> requires an account. You are responsible for keeping your sign-in details confidential and for activity that takes place under your account. Tell us immediately if you believe your account has been used without your permission. Separate terms presented when you register apply to your use of <?php echo e(portal_name()); ?>.</p>

      <h2 id="content">4. Our content</h2>
      <p>The text, graphics, logos and other material on this website belong to <?php echo e($company['name']); ?> or to those who have licensed it to us, and are protected by copyright and trademark law. You may view and print pages for your own personal, non-commercial use. Any other use requires our written permission.</p>

      <h2 id="information">5. General information only</h2>
      <p>The content of this website is provided for general information. It is not professional advice and should not be relied on as a substitute for advice that takes account of your own circumstances. Please contact us directly to discuss your needs.</p>

      <h2 id="links">6. Links to other websites</h2>
      <p>This website may link to sites operated by others. We provide these links for convenience, do not control those sites and are not responsible for their content or their privacy practices.</p>

      <h2 id="disclaimer">7. Disclaimer</h2>
      <p>We work to keep this website accurate and available, but it is provided "as is" and "as available". To the fullest extent permitted by law, we disclaim all warranties, express or implied, including warranties of merchantability, fitness for a particular purpose and non-infringement.</p>

      <h2 id="liability">8. Limitation of liability</h2>
      <p>To the fullest extent permitted by law, <?php echo e($company['name']); ?> will not be liable for any indirect, incidental, special or consequential loss arising from your use of, or inability to use, this website. Nothing in these terms limits liability that cannot be limited by law.</p>

      <h2 id="law">9. Governing law</h2>
      <p>These terms are governed by the laws of the State of <?php echo e($state); ?>, without regard to its conflict of law rules. Any dispute relating to these terms or to this website will be heard in the state or federal courts located in <?php echo e($state); ?>.</p>

      <h2 id="changes">10. Changes to these terms</h2>
      <p>We may update these terms from time to time. The date at the top of this page shows when they were last changed. Your continued use of the site after a change means you accept the updated terms.</p>

      <h2 id="contact">11. Contact</h2>
      <p>
        <strong><?php echo e($legal); ?></strong><br>
        <?php echo e(arr($hq, 'street', '')); ?><br>
        <?php echo e(arr($hq, 'city', '')); ?>, <?php echo e(arr($hq, 'state', '')); ?> <?php echo e(arr($hq, 'zip', '')); ?><br>
        <a href="mailto:<?php echo e(arr($company, 'emails.info', '')); ?>"><?php echo e(arr($company, 'emails.info', '')); ?></a> &middot; <?php echo e(arr($hq, 'phone', '')); ?>
      </p>
    </div>

    <aside>
      <div class="panel">
        <h2>On this page</h2>
        <ol class="toc">
          <?php foreach ($sections as $id => $label) { ?>
          <li><a href="#<?php echo $id; ?>"><?php echo e($label); ?></a></li>
          <?php } ?>
        </ol>
      </div>
      <div class="panel panel--tint">
        <h2>Related</h2>
        <ul class="link-list">
          <li><a href="/privacy">Privacy policy <?php echo icon('arrow-right', 'icon--sm'); ?></a></li>
          <li><a href="/security">Security <?php echo icon('arrow-right', 'icon--sm'); ?></a></li>
        </ul>
      </div>
    </aside>
  </div>
</section>
