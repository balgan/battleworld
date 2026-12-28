<?php /** Minimal layout for print views and stand-alone pages. */ ?>
<!doctype html>
<html lang="en">
<head>
<?php require __DIR__ . '/_head.php'; ?>
</head>
<body>
<?= $content ?>
<?= debug_panel() ?>
</body>
</html>
