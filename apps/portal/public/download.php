<?php
/**
 * Direct file download for links sent by email and the legacy mobile app.
 *
 *   /download.php?file=<path below the upload directory>[&inline=1]
 */
require dirname(__DIR__) . '/src/bootstrap.php';

$GLOBALS['route_name'] = 'download_file';
require_login();

$file = isset($_GET['file']) ? (string)$_GET['file'] : '';
$path = UPLOAD_DIR . '/' . $file;

if ($file === '' || !is_file($path)) {
    audit('download_file', 'file=' . substr($file, 0, 300) . ' missing');
    not_found('The requested file is not available.');
}

audit('download_file', 'file=' . substr($file, 0, 300));

$disposition = isset($_GET['inline']) ? 'inline' : 'attachment';
header('Content-Type: ' . content_type_for($path));
header('Content-Length: ' . filesize($path));
header('Content-Disposition: ' . $disposition . '; filename="' . str_replace('"', '', basename($path)) . '"');
readfile($path);
