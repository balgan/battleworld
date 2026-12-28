<?php
/**
 * Document downloads (brochures, press kit).
 * Usage: /download.php?file=company-overview.pdf
 */

require_once dirname(__DIR__) . '/src/bootstrap.php';
require_once APP_ROOT . '/src/lib/brochures.php';

$file = isset($_GET['file']) ? $_GET['file'] : '';
if ($file === '') {
    redirect('/about#downloads');
}

brochures_refresh();

$path = DOCUMENT_DIR . '/' . $file;

// Cache directory not writable (read-only deploy): render the document on the fly.
$catalog = brochure_catalog();
if (isset($catalog[$file]) && !is_file($path)) {
    $pdf = brochure_render($file);
    header('Content-Type: application/pdf');
    header('Content-Length: ' . strlen($pdf));
    header('Content-Disposition: inline; filename="' . $file . '"');
    echo $pdf;
    exit;
}

if (!is_readable($path) || is_dir($path)) {
    header('HTTP/1.1 404 Not Found');
    header('Content-Type: text/html; charset=utf-8');
    echo '<!DOCTYPE html><title>Document not found</title><h1>Document not found</h1>'
        . '<p>The document you requested is not available. Return to <a href="/about#downloads">company documents</a>.</p>';
    exit;
}

$types = array(
    'pdf'  => 'application/pdf',
    'txt'  => 'text/plain',
    'csv'  => 'text/csv',
    'doc'  => 'application/msword',
    'docx' => 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    'zip'  => 'application/zip',
    'svg'  => 'image/svg+xml',
    'png'  => 'image/png',
    'jpg'  => 'image/jpeg',
);
$extension = strtolower(pathinfo($path, PATHINFO_EXTENSION));
$type = isset($types[$extension]) ? $types[$extension] : 'application/octet-stream';

header('Content-Type: ' . $type);
header('Content-Length: ' . filesize($path));
header('Content-Disposition: ' . ($extension === 'pdf' ? 'inline' : 'attachment') . '; filename="' . basename($path) . '"');
header('Cache-Control: private, max-age=300');

readfile($path);
