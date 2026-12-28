<?php
/**
 * Job application form. Shared by the role page and the general application page.
 * Expects: $apply_position (title or ''), $apply_values (array), $apply_errors (array)
 */
$apply_values = isset($apply_values) ? $apply_values : array();
$apply_errors = isset($apply_errors) ? $apply_errors : array();
$field = function ($key) use ($apply_values) {
    return isset($apply_values[$key]) ? e($apply_values[$key]) : '';
};
$max_bytes = (int) $config['uploads']['max_bytes'];
?>
<?php if ($apply_errors) { ?>
<div class="alert alert--error" role="alert">
  <?php echo icon('info'); ?>
  <div>
    <p><strong>Please check the following and try again.</strong></p>
    <ul style="margin:.4em 0 0">
      <?php foreach ($apply_errors as $error) { ?><li><?php echo e($error); ?></li><?php } ?>
    </ul>
  </div>
</div>
<?php } ?>

<form class="form" action="/careers/apply" method="post" enctype="multipart/form-data">
  <div class="field">
    <label for="apply-position">Position</label>
    <select id="apply-position" name="position">
      <option value="General application">General application</option>
      <?php foreach (jobs_all() as $j) { ?>
      <option value="<?php echo e($j['title']); ?>"<?php echo $apply_position === $j['title'] ? ' selected' : ''; ?>><?php echo e($j['title']); ?> (<?php echo e(arr($j, 'location', '')); ?>)</option>
      <?php } ?>
    </select>
  </div>

  <div class="form__row">
    <div class="field">
      <label for="apply-name">Full name <span class="req">*</span></label>
      <input id="apply-name" type="text" name="name" value="<?php echo $field('name'); ?>" autocomplete="name" required>
    </div>
    <div class="field">
      <label for="apply-email">Email address <span class="req">*</span></label>
      <input id="apply-email" type="email" name="email" value="<?php echo $field('email'); ?>" autocomplete="email" required>
    </div>
  </div>

  <div class="form__row">
    <div class="field">
      <label for="apply-phone">Phone number</label>
      <input id="apply-phone" type="tel" name="phone" value="<?php echo $field('phone'); ?>" autocomplete="tel">
    </div>
    <div class="field">
      <label for="apply-link">LinkedIn or portfolio link</label>
      <input id="apply-link" type="url" name="link" value="<?php echo $field('link'); ?>" placeholder="https://">
    </div>
  </div>

  <div class="field">
    <label for="apply-resume">Resume <span class="req">*</span></label>
    <input id="apply-resume" type="file" name="resume" aria-describedby="apply-resume-hint" data-max="<?php echo $max_bytes; ?>" required>
    <span class="hint" id="apply-resume-hint">PDF, Word or text document, up to <?php echo round($max_bytes / 1048576); ?> MB.</span>
  </div>

  <div class="field">
    <label for="apply-note">Anything else you would like us to know?</label>
    <textarea id="apply-note" name="note" rows="5"><?php echo $field('note'); ?></textarea>
  </div>

  <label class="check">
    <input type="checkbox" name="consent" value="1" required>
    <span>I agree that <?php echo e($company['name']); ?> may store my details and resume for recruitment purposes, as described in the <a href="/privacy">privacy policy</a>.</span>
  </label>

  <div class="form__actions">
    <button type="submit" class="btn btn--primary btn--lg">Submit application</button>
    <p class="form__note">We reply to every application within ten business days.</p>
  </div>
</form>
