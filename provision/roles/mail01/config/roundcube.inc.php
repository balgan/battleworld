<?php
// mail01 webmail settings. The image includes every *.php in /var/roundcube/config after its own generated
// configuration, so the values here win. Site-specific values come from site.json next to this file.
$site = json_decode((string) @file_get_contents(__DIR__ . '/site.json'), true) ?: [];
$domain = $site['domain'] ?? '';

$config['product_name'] = $site['product_name'] ?? 'Webmail';
$config['support_url'] = $site['support_url'] ?? '';

// Sign in with "jsmith" or "jsmith@<domain>".
$config['username_domain'] = $domain;
$config['username_domain_forced'] = false;
$config['mail_domain'] = $domain;
$config['login_lc'] = 2;

// Mail server on the same Docker network: plain IMAP, authenticated submission without TLS.
$config['imap_host'] = 'mailserver:143';
$config['smtp_host'] = 'mailserver:587';
$config['smtp_user'] = '%u';
$config['smtp_pass'] = '%p';
$config['smtp_helo_host'] = $domain ? 'webmail.' . $domain : 'webmail';

// Folders as the mail server creates them.
$config['drafts_mbox'] = 'Drafts';
$config['sent_mbox'] = 'Sent';
$config['junk_mbox'] = 'Junk';
$config['trash_mbox'] = 'Trash';
$config['archive_mbox'] = 'Archive';
$config['create_default_folders'] = false;

// Logs as plain files (bind-mounted to /var/log/roundcube on the host): userlogins.log has every successful and
// failed sign-in with the client address, errors.log PHP and IMAP errors, sendmail.log every message sent.
$config['log_driver'] = 'file';
$config['log_dir'] = '/var/log/roundcube/';
$config['log_logins'] = true;
$config['smtp_log'] = true;

// The edge proxy terminates TLS; trust its X-Forwarded-For and X-Forwarded-Proto headers and nobody else's.
$config['proxy_whitelist'] = $site['proxies'] ?? [];

// No throttling of sign-in attempts.
$config['login_rate_limit'] = 0;

$config['session_lifetime'] = 60;
$config['identities_level'] = 0;
$config['language'] = 'en_US';
$config['htmleditor'] = 0;
