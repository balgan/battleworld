<?php
/**
 * Minimal stand-in for the cloud metadata service, used only by smoke.sh.
 * Like the real one it refuses requests that lack the Metadata-Flavor header.
 */
$flavor = isset($_SERVER['HTTP_METADATA_FLAVOR']) ? $_SERVER['HTTP_METADATA_FLAVOR'] : '';
header('Metadata-Flavor: Google');
header('Server: Metadata Server for VM');

if ($flavor !== 'Google') {
    http_response_code(403);
    header('Content-Type: text/html; charset=UTF-8');
    echo "Missing required header \"Metadata-Flavor\": \"Google\"\n";
    return;
}

$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if ($path === '/computeMetadata/v1/instance/service-accounts/default/token') {
    header('Content-Type: application/json');
    echo json_encode(array('access_token' => 'ya29.smoke-test-token-not-real', 'expires_in' => 3599, 'token_type' => 'Bearer'));
    return;
}
if ($path === '/computeMetadata/v1/instance/hostname') {
    header('Content-Type: application/text');
    echo 'web01.c.smoke-test.internal';
    return;
}
http_response_code(404);
echo "Not found\n";
