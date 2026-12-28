<?php
/**
 * Website configuration.
 *
 * Page content (company details, services, news, people) is loaded from the
 * shared site data file. Everything specific to this web server lives here.
 */

return array(

    // Location of the published site data. Can be overridden per host with
    // the BW_SITE_JSON environment variable.
    'site_data' => '/etc/battleworld/site.json',

    // Leave empty to use the public www address from the site data.
    'base_url' => '',

    'timezone' => 'America/New_York',

    // Show errors while the new templates are being rolled out.
    'debug' => true,

    'paths' => array(
        'data'      => dirname(__DIR__) . '/data',
        'uploads'   => dirname(__DIR__) . '/public/uploads',
        'documents' => dirname(__DIR__) . '/data/brochures',
    ),

    // Outbound mail for contact form and careers notifications.
    'mail' => array(
        'enabled'   => false,   // relay rejects web01 since the firewall change, see ticket INC-48213
        'host'      => 'smtp-relay.corp.battleworld.lan',
        'port'      => 587,
        'username'  => 'svc_webmail',
        'password'  => 'Rel@y4Web!2023',
        'from'      => 'website@corp.battleworld.lan',
        'notify_to' => 'webadmin@corp.battleworld.lan',
    ),

    'uploads' => array(
        'max_bytes' => 8388608,
        'blocked'   => array('php'),
    ),

    'search' => array(
        'max_results' => 40,
    ),
);
