<?php
/**
 * Flat-file storage for form submissions and the homepage announcement.
 * The site has no database; everything lands in CSV files under data/.
 */

function storage_path($name)
{
    return DATA_DIR . '/' . $name;
}

function storage_headers($name)
{
    $headers = array(
        'contact_submissions.csv' => array('received_at', 'name', 'email', 'phone', 'topic', 'message', 'ip_address', 'user_agent'),
        'newsletter.csv'          => array('subscribed_at', 'email', 'source', 'ip_address'),
        'applications.csv'        => array('received_at', 'reference', 'name', 'email', 'phone', 'position', 'resume', 'note', 'ip_address'),
    );
    return isset($headers[$name]) ? $headers[$name] : array();
}

function csv_append($name, $row)
{
    $path = storage_path($name);
    $new = !file_exists($path) || filesize($path) === 0;
    $fh = fopen($path, 'a');
    if (!$fh) {
        return false;
    }
    flock($fh, LOCK_EX);
    if ($new && storage_headers($name)) {
        fputcsv($fh, storage_headers($name));
    }
    fputcsv($fh, $row);
    flock($fh, LOCK_UN);
    fclose($fh);
    return true;
}

/** Returns rows as associative arrays keyed by the header line, newest first. */
function csv_read($name)
{
    $path = storage_path($name);
    if (!is_file($path)) {
        return array();
    }
    $rows = array();
    $fh = fopen($path, 'r');
    $header = fgetcsv($fh);
    while ($header && ($line = fgetcsv($fh)) !== false) {
        if ($line === array(null)) {
            continue;
        }
        $row = array();
        foreach ($header as $i => $key) {
            $row[$key] = isset($line[$i]) ? $line[$i] : '';
        }
        $rows[] = $row;
    }
    fclose($fh);
    return array_reverse($rows);
}

function announcement_get()
{
    $path = storage_path('announcement.html');
    return is_file($path) ? trim((string) file_get_contents($path)) : '';
}

function announcement_set($html)
{
    return file_put_contents(storage_path('announcement.html'), $html, LOCK_EX) !== false;
}

/**
 * First-run setup: create the submission files and bring across the inquiries
 * and subscribers carried over from the previous website's inbox export.
 */
function storage_init()
{
    if (!is_dir(DATA_DIR) || !is_writable(DATA_DIR)) {
        return;
    }
    if (is_file(storage_path('contact_submissions.csv'))) {
        return;
    }
    storage_import_archive();
}

function storage_import_archive()
{
    global $company, $profile;

    $first = array('James', 'Maria', 'Robert', 'Linda', 'Michael', 'Patricia', 'David', 'Jennifer', 'William', 'Angela',
        'Marcus', 'Priya', 'Thomas', 'Karen', 'Luis', 'Sandra', 'Kevin', 'Denise', 'Omar', 'Rachel', 'Brian', 'Yolanda',
        'Greg', 'Hannah', 'Terrence', 'Mei', 'Scott', 'Alicia', 'Victor', 'Joanne');
    $last = array('Whitaker', 'Delgado', 'Brennan', 'Okafor', 'Lindqvist', 'Ramirez', 'Castellano', 'Novak', 'Hollis',
        'Fitzgerald', 'Nakamura', 'Abernathy', 'Petrov', 'Salazar', 'Womack', 'Greer', 'Tran', 'Mcallister', 'Dubois',
        'Hartwell', 'Singh', 'Kowalski', 'Bautista', 'Thornton', 'Eze', 'Lombardi', 'Stratton', 'Vance', 'Yoder', 'Pruitt');
    $mailhosts = array('example.com', 'example.net', 'example.org', 'mail.example.com', 'inbox.example.net');
    $agents = array(
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36',
        'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1',
        'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.6 Safari/605.1.15',
        'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0',
        'Mozilla/5.0 (Linux; Android 14; SM-S911U) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36',
    );

    $services = array();
    foreach (services_all() as $s) {
        $services[] = $s['name'];
    }
    if (!$services) {
        $services = array('your services');
    }
    $offices = array();
    foreach (offices_all() as $o) {
        $offices[] = $o['city'];
    }
    $area    = arr($company, 'hq.area_code', '555');
    $city    = arr($company, 'hq.city', 'the city');
    $portal  = portal_name();
    $invoice = arr($profile, 'portal.invoice.singular', 'invoice');
    $idlabel = arr($profile, 'portal.customer.id_label', 'account number');

    $templates = array(
        array('Services', 'Hello, I would like more information about {service}. Could someone call me back this week? Mornings are best.'),
        array('General inquiry', 'I am having trouble signing in to {portal}. It says my account is locked. My date of birth is {dob} if you need it to find me.'),
        array('General inquiry', 'Please update the phone number on my account to {phone}. The old number is no longer in service. Thank you.'),
        array('Billing', 'I think I was charged twice on my last {invoice}. Can someone from billing contact me? My {idlabel} is {id}.'),
        array('General inquiry', 'Can you tell me the holiday hours for your {office} location?'),
        array('Services', 'We are interested in {service} for our organization. Who is the right person to speak with?'),
        array('General inquiry', 'I sent an email last week and have not heard back. Please call me at {phone} when you can.'),
        array('Services', 'Is {service} available at your {office} location, or only at the main office?'),
        array('Billing', 'I need a copy of my {invoice} from last month for my records. Please send it to this email address.'),
        array('Media', 'I am a reporter with the {city} Business Journal working on a piece for Thursday. Could your communications team reach out today?'),
        array('Website feedback', 'The link in your last newsletter goes to a page that does not load on my phone. Just letting you know.'),
        array('General inquiry', 'I would like to speak with a manager about my recent experience. I can be reached after 5pm at {phone}.'),
        array('Careers', 'I applied for a position two weeks ago and wanted to confirm my application was received.'),
        array('Services', 'Do you offer {service} on weekends? I work during the week and cannot come in before 6pm.'),
    );

    mt_srand(crc32(arr($company, 'name', 'site')));
    $today = strtotime(site_today() . ' 12:00:00');

    $pick = function ($list) {
        return $list[mt_rand(0, count($list) - 1)];
    };
    $person = function () use ($pick, $first, $last, $mailhosts, $area) {
        $f = $pick($first);
        $l = $pick($last);
        $styles = array(strtolower($f . '.' . $l), strtolower($f[0] . $l), strtolower($f . $l . mt_rand(2, 89)), strtolower($l . '.' . $f));
        return array(
            'name'  => $f . ' ' . $l,
            'email' => $pick($styles) . '@' . $pick($mailhosts),
            'phone' => sprintf('(%s) 555-01%02d', $area, mt_rand(0, 99)),
        );
    };
    $ip = function () {
        $nets = array('203.0.113.', '198.51.100.', '192.0.2.');
        return $nets[mt_rand(0, 2)] . mt_rand(2, 253);
    };

    $contacts = array();
    for ($i = 0; $i < 16; $i++) {
        $p = $person();
        $tpl = $templates[$i % count($templates)];
        $message = strtr($tpl[1], array(
            '{service}' => $pick($services),
            '{portal}'  => $portal,
            '{office}'  => $pick($offices),
            '{phone}'   => $p['phone'],
            '{invoice}' => $invoice,
            '{idlabel}' => $idlabel,
            '{id}'      => (string) mt_rand(10000000, 99999999),
            '{city}'    => $city,
            '{dob}'     => sprintf('%02d/%02d/%d', mt_rand(1, 12), mt_rand(1, 28), mt_rand(1948, 2001)),
        ));
        $when = $today - mt_rand(3, 210) * 86400 - mt_rand(0, 36000);
        $contacts[] = array(date('Y-m-d H:i:s', $when), $p['name'], $p['email'], $p['phone'], $tpl[0], $message, $ip(), $pick($agents));
    }
    usort($contacts, function ($a, $b) {
        return strcmp($a[0], $b[0]);
    });

    $subscribers = array();
    for ($i = 0; $i < 28; $i++) {
        $p = $person();
        $when = $today - mt_rand(3, 380) * 86400 - mt_rand(0, 50000);
        $subscribers[] = array(date('Y-m-d H:i:s', $when), $p['email'], $pick(array('footer', 'footer', 'footer', 'news', 'event')), $ip());
    }
    usort($subscribers, function ($a, $b) {
        return strcmp($a[0], $b[0]);
    });
    mt_srand();

    foreach ($contacts as $row) {
        csv_append('contact_submissions.csv', $row);
    }
    foreach ($subscribers as $row) {
        csv_append('newsletter.csv', $row);
    }
}
