<?php
$meta['title'] = 'Privacy policy';
$meta['description'] = 'How ' . $company['name'] . ' collects, uses and protects personal information.';

$updated    = date_days_ago(118);
$legal      = arr($company, 'legal_name', $company['name']);
$hq         = (array) arr($company, 'hq', array());
$regulatory = (array) arr($profile, 'regulatory', array());
$nouns      = customer_word(true);
$privacy    = arr($company, 'emails.privacy', arr($company, 'emails.info', ''));

$sections = array(
    'collect'   => 'Information we collect',
    'use'       => 'How we use information',
    'share'     => 'When we share information',
    'cookies'   => 'Cookies and analytics',
    'security'  => 'How we protect information',
    'retention' => 'How long we keep information',
    'rights'    => 'Your choices and rights',
    'children'  => 'Children',
    'changes'   => 'Changes to this policy',
    'contact'   => 'Contact us',
);

page_hero(
    'Privacy policy',
    'This policy explains what personal information ' . $company['name'] . ' collects, why we collect it and the choices you have.',
    array(array('Privacy policy', null)),
    'Legal'
);
?>

<section class="section">
  <div class="container with-sidebar">
    <div class="prose">
      <p class="updated"><?php echo icon('calendar', 'icon--sm'); ?>Last updated: <?php echo e(fmt_date($updated)); ?></p>

      <p><?php echo e($legal); ?> ("<?php echo e($company['name']); ?>", "we", "us") respects your privacy. This policy applies to this website, to <?php echo e(portal_name()); ?> and to the information we handle when we provide services to our <?php echo e($nouns); ?>.</p>

      <h2 id="collect">1. Information we collect</h2>
      <p>We collect information in three ways:</p>
      <ul>
        <li><strong>Information you give us.</strong> Your name, contact details and the content of your message when you complete a form, subscribe to our newsletter, apply for a job or contact us by phone or email.</li>
        <li><strong>Information created when we serve you.</strong> Account details, records of the services we provide, billing information and the messages and documents you exchange with us through <?php echo e(portal_name()); ?>.</li>
        <li><strong>Information collected automatically.</strong> Your IP address, browser type, the pages you visit and the time of your visit, collected through server logs and cookies.</li>
      </ul>

      <h2 id="use">2. How we use information</h2>
      <p>We use personal information to provide and improve our services, respond to inquiries, process payments, keep our systems secure, meet our legal obligations and, where you have agreed, send you news and updates. We do not sell personal information.</p>

      <h2 id="share">3. When we share information</h2>
      <p>We share personal information only when it is needed to serve you or when the law requires it:</p>
      <ul>
        <li>with service providers who work on our behalf under written agreements that require them to protect your information;</li>
        <li>with professional advisers, auditors and insurers;</li>
        <li>with regulators, courts or law enforcement when we are legally required to do so;</li>
        <li>with a successor organization in the event of a merger or reorganization.</li>
      </ul>
      <?php if ($regulatory) { ?>
      <p>Some of the information we hold is protected by specific laws and standards, including <?php echo e(human_list($regulatory)); ?>. Where those rules give your information greater protection than this policy, we follow those rules.</p>
      <?php } ?>

      <h2 id="cookies">4. Cookies and analytics</h2>
      <p>This website uses a small number of cookies. Essential cookies remember your cookie choice and keep you signed in. With your permission we also use analytics cookies to understand how the site is used so we can improve it. You can change your choice at any time by clearing your browser cookies for this site.</p>

      <h2 id="security">5. How we protect information</h2>
      <p>We use administrative, technical and physical safeguards designed to protect personal information, including access controls, encryption in transit and regular staff training. No method of storage or transmission is completely secure, and we encourage you to use a strong, unique password for <?php echo e(portal_name()); ?>. If you believe you have found a security issue, please see our <a href="/security">security page</a>.</p>

      <h2 id="retention">6. How long we keep information</h2>
      <p>We keep personal information for as long as we need it to provide our services and to meet legal, accounting and regulatory requirements. Inquiries sent through this website are kept for up to 24 months. Job applications are kept for 12 months unless you ask us to remove them sooner.</p>

      <h2 id="rights">7. Your choices and rights</h2>
      <p>Depending on where you live, you may have the right to ask for a copy of the personal information we hold about you, to ask us to correct or delete it, and to opt out of marketing messages. To make a request, contact us using the details below. We will verify your identity before acting on a request and will respond within the time the law allows.</p>

      <h2 id="children">8. Children</h2>
      <p>This website is not directed to children under 13 and we do not knowingly collect personal information from children through it. A parent or guardian who believes a child has sent us information can contact us to have it removed.</p>

      <h2 id="changes">9. Changes to this policy</h2>
      <p>We review this policy at least once a year. When we make changes we will post the updated policy here and change the date at the top of the page. If the changes are significant we will also tell you by email or through <?php echo e(portal_name()); ?>.</p>

      <h2 id="contact">10. Contact us</h2>
      <p>Questions about this policy or about your information can be sent to our privacy team:</p>
      <p>
        <strong><?php echo e($legal); ?></strong><br>
        Attn: Privacy Office<br>
        <?php echo e(arr($hq, 'street', '')); ?><br>
        <?php echo e(arr($hq, 'city', '')); ?>, <?php echo e(arr($hq, 'state', '')); ?> <?php echo e(arr($hq, 'zip', '')); ?><br>
        <a href="mailto:<?php echo e($privacy); ?>"><?php echo e($privacy); ?></a> &middot; <?php echo e(arr($hq, 'phone', '')); ?>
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
          <li><a href="/terms">Terms of use <?php echo icon('arrow-right', 'icon--sm'); ?></a></li>
          <li><a href="/security">Security <?php echo icon('arrow-right', 'icon--sm'); ?></a></li>
        </ul>
      </div>
    </aside>
  </div>
</section>
