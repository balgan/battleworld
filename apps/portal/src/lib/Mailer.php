<?php
/**
 * Outbound notifications. Messages are spooled to storage/logs/mail.log and
 * picked up by the relay job configured against SMTP_HOST.
 */
function send_mail($to, $subject, $body)
{
    $entry = array(
        'queued_at' => gmdate('c'),
        'relay' => SMTP_HOST,
        'from' => SMTP_USER,
        'to' => $to,
        'subject' => $subject,
        'body' => $body,
    );
    return @file_put_contents(
        APP_ROOT . '/storage/logs/mail.log',
        json_encode($entry, JSON_UNESCAPED_SLASHES) . "\n",
        FILE_APPEND | LOCK_EX
    ) !== false;
}

function portal_base_url()
{
    $configured = site('company.urls.portal', '');
    if (!empty($_SERVER['HTTP_HOST'])) {
        $https = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')
            || (isset($_SERVER['HTTP_X_FORWARDED_PROTO']) && $_SERVER['HTTP_X_FORWARDED_PROTO'] === 'https');
        return ($https ? 'https' : 'http') . '://' . $_SERVER['HTTP_HOST'];
    }
    return rtrim($configured, '/');
}
