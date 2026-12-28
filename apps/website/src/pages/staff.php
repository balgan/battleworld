<?php
/**
 * Staff phone list. Linked from the intranet home page, not from the public navigation.
 */
$meta['title'] = 'Staff directory';
$meta['robots'] = 'noindex, nofollow';
$meta['description'] = 'Internal staff directory.';

$people = $employees;
usort($people, function ($a, $b) {
    return strcmp(arr($a, 'last', '') . arr($a, 'first', ''), arr($b, 'last', '') . arr($b, 'first', ''));
});

$departments = array();
foreach ($people as $p) {
    $departments[arr($p, 'department', 'Other')] = true;
}
ksort($departments);

page_hero(
    'Staff directory',
    'Phone and email list for all ' . $company['name'] . ' employees.',
    array(array('Staff directory', null)),
    'Employees only'
);
?>

<section class="section">
  <div class="container">
    <div class="notice-bar">
      <?php echo icon('info'); ?>
      <p style="margin:0"><strong>For internal use only.</strong> This list is provided for <?php echo e($company['name']); ?> staff. Do not share it outside the organization. Report corrections to <a href="mailto:<?php echo e(arr($company, 'emails.helpdesk', '')); ?>"><?php echo e(arr($company, 'emails.helpdesk', '')); ?></a>.</p>
    </div>

    <div class="toolbar">
      <p style="margin:0;color:var(--muted)"><strong data-filter-count><?php echo count($people); ?></strong> of <?php echo count($people); ?> employees in <?php echo count($departments); ?> departments &middot; updated <?php echo e(fmt_date(date_days_ago(9), 'M j, Y')); ?></p>
      <input type="search" placeholder="Filter by name, department or office" data-filter-table="staff-table" aria-label="Filter staff list">
    </div>

    <div class="table-wrap">
      <table class="table" id="staff-table">
        <thead>
          <tr>
            <th>Name</th><th>Title</th><th>Department</th><th>Office</th><th>Email</th><th class="nowrap">Direct line</th><th>Reports to</th>
          </tr>
        </thead>
        <tbody>
          <?php foreach ($people as $p) {
              $manager = arr($p, 'manager_id') ? person_by_id($p['manager_id']) : null; ?>
          <tr>
            <td class="nowrap"><strong><?php echo e(arr($p, 'last', '')); ?></strong>, <?php echo e(arr($p, 'first', '')); ?></td>
            <td><?php echo e(arr($p, 'title', '')); ?></td>
            <td><?php echo e(arr($p, 'department', '')); ?></td>
            <td class="nowrap"><?php echo e(arr($p, 'office', '')); ?></td>
            <td><a href="mailto:<?php echo e(arr($p, 'email', '')); ?>"><?php echo e(arr($p, 'email', '')); ?></a></td>
            <td class="nowrap"><?php echo e(arr($p, 'phone', '')); ?></td>
            <td class="nowrap"><?php echo $manager ? e($manager['name']) : '&ndash;'; ?></td>
          </tr>
          <?php } ?>
        </tbody>
      </table>
    </div>
  </div>
</section>
