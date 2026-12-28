<?php
$meta['title'] = 'Security and responsible disclosure';
$meta['description'] = 'How ' . $company['name'] . ' protects information and how to report a security vulnerability.';

$updated  = date_days_ago(64);
$certs    = (array) arr($company, 'certifications', array());
$security = arr($company, 'emails.security', arr($company, 'emails.info', ''));
$domain   = arr($company, 'domain', '');
$nouns    = customer_word(true);

page_hero(
    'Security',
    'Protecting the information our ' . $nouns . ' trust us with is central to everything we do.',
    array(array('Security', null)),
    'Trust and safety'
);
?>

<section class="section">
  <div class="container">
    <?php section_head('Our approach', 'How we protect your information', '', 'section-head--left'); ?>
    <div class="grid grid--3">
      <div class="card">
        <span class="icon-badge"><?php echo icon('lock'); ?></span>
        <h3>Access on a need-to-know basis</h3>
        <p>Staff can reach only the information their role requires, and access is reviewed whenever someone changes role or leaves.</p>
      </div>
      <div class="card">
        <span class="icon-badge"><?php echo icon('shield'); ?></span>
        <h3>Protected in transit</h3>
        <p>Connections to this website and to <?php echo e(portal_name()); ?> are encrypted, and sensitive records are never sent by ordinary email.</p>
      </div>
      <div class="card">
        <span class="icon-badge"><?php echo icon('users'); ?></span>
        <h3>A trained team</h3>
        <p>Every employee completes security and privacy training when they join and again each year, with regular phishing exercises.</p>
      </div>
    </div>

    <?php if ($certs) { ?>
    <ul class="cert-grid" style="margin-top:28px">
      <?php foreach ($certs as $cert) { ?><li><?php echo icon('shield'); ?><span><?php echo e($cert); ?></span></li><?php } ?>
    </ul>
    <?php } ?>
  </div>
</section>

<section class="section section--alt" id="disclosure">
  <div class="container with-sidebar">
    <div class="prose">
      <p class="updated"><?php echo icon('calendar', 'icon--sm'); ?>Policy last updated: <?php echo e(fmt_date($updated)); ?></p>
      <h2>Responsible disclosure policy</h2>
      <p>We welcome reports from security researchers and members of the public. If you believe you have found a vulnerability in a <?php echo e($company['name']); ?> system, please tell us so we can fix it.</p>

      <h3>How to report</h3>
      <p>Email <a href="mailto:<?php echo e($security); ?>"><?php echo e($security); ?></a> with a description of the issue, the address or system affected, the steps needed to reproduce it and any supporting evidence. Please write in English.</p>

      <h3>What you can expect from us</h3>
      <ul>
        <li>We will acknowledge your report within three business days.</li>
        <li>We will keep you informed while we investigate and tell you when the issue is resolved.</li>
        <li>We will not take legal action against you for research carried out in good faith and in line with this policy.</li>
        <li>With your permission, we will thank you publicly once the issue is fixed.</li>
      </ul>

      <h3>What we ask of you</h3>
      <ul>
        <li>Give us reasonable time to fix an issue before you share it with anyone else.</li>
        <li>Do not access, change or delete information that does not belong to you. If you come across personal information, stop and report it.</li>
        <li>Do not carry out testing that could degrade our services, including denial of service, or use social engineering against our staff or <?php echo e($nouns); ?>.</li>
      </ul>

      <h3>Scope</h3>
      <p>This policy covers systems operated by <?php echo e($company['name']); ?><?php if ($domain !== '') { ?>, including this website and other services under <span class="mono"><?php echo e($domain); ?></span><?php } ?>. Services run by third parties on our behalf are outside its scope; please report issues with those to the provider concerned.</p>

      <p>Machine-readable contact details are published at <a href="/.well-known/security.txt"><span class="mono">/.well-known/security.txt</span></a>.</p>
    </div>

    <aside>
      <div class="panel panel--dark">
        <h2>Report a vulnerability</h2>
        <ul class="contact-list">
          <li><?php echo icon('mail'); ?><span><strong>Security team</strong><a href="mailto:<?php echo e($security); ?>"><?php echo e($security); ?></a></span></li>
          <li><?php echo icon('clock'); ?><span><strong>Acknowledgement</strong>Within three business days</span></li>
        </ul>
      </div>
      <div class="panel">
        <h2>Suspicious message?</h2>
        <p>We will never ask for your password by email, text or phone. If you receive a message claiming to be from us that does not look right, forward it to <a href="mailto:<?php echo e($security); ?>"><?php echo e($security); ?></a> and delete it.</p>
      </div>
    </aside>
  </div>
</section>
