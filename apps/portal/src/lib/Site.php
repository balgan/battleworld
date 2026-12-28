<?php
/**
 * Tenant definition (company, theme and portal vocabulary) loaded from the site file.
 */
class Site
{
    public static $data = array();

    public static function load($file)
    {
        $data = null;
        if (is_readable($file)) {
            $data = json_decode((string)file_get_contents($file), true);
        }
        if (!is_array($data)) {
            $data = array();
        }
        self::$data = array_replace_recursive(self::defaults(), $data);
    }

    public static function get($path, $default = null)
    {
        $node = self::$data;
        foreach (explode('.', $path) as $key) {
            if (!is_array($node) || !array_key_exists($key, $node)) {
                return $default;
            }
            $node = $node[$key];
        }
        return $node === null ? $default : $node;
    }

    private static function defaults()
    {
        return array(
            'meta' => array('instance_id' => 'local', 'industry' => 'general'),
            'company' => array(
                'name' => 'Customer Portal',
                'legal_name' => 'Customer Portal',
                'short_name' => 'Portal',
                'tagline' => '',
                'hq' => array('street' => '', 'city' => '', 'state' => '', 'zip' => '', 'phone' => ''),
                'urls' => array('www' => '/', 'portal' => '/'),
                'emails' => array('support' => 'support@localhost', 'billing' => 'billing@localhost',
                    'privacy' => 'privacy@localhost'),
                'theme' => array(
                    'primary' => '#1D4ED8', 'secondary' => '#1E3A8A', 'accent' => '#F59E0B', 'background' => '#F6F8FB',
                    'font_heading' => "'Segoe UI', system-ui, sans-serif",
                    'font_body' => "'Segoe UI', system-ui, sans-serif",
                ),
            ),
            'profile' => array(
                'name' => 'General',
                'portal' => array(
                    'name' => 'Customer Portal',
                    'tagline' => 'Your account, in one place.',
                    'login_blurb' => 'Sign in to view your account, pay invoices and contact our team.',
                    'admin_title' => 'Administration',
                    'customer' => array('singular' => 'customer', 'plural' => 'customers', 'type' => 'individual',
                        'id_label' => 'Customer no.', 'id_gen' => 'id:CUS:8', 'fields' => array()),
                    'record' => array('singular' => 'request', 'plural' => 'requests', 'fields' => array(),
                        'statuses' => array('Open', 'In progress', 'Closed')),
                    'invoice' => array('singular' => 'invoice', 'plural' => 'invoices'),
                    'document_types' => array('General document'),
                    'message_subjects' => array('General question'),
                ),
            ),
        );
    }
}

function site($path, $default = null)
{
    return Site::get($path, $default);
}

/**
 * Portal vocabulary lookup.
 *   vocab('customer')            -> "patient"
 *   vocab('record', true)        -> "appointments"
 *   vocab('invoice', true, true) -> "Statements"
 */
function vocab($entity, $plural = false, $capitalise = false)
{
    $word = site('profile.portal.' . $entity . '.' . ($plural ? 'plural' : 'singular'), $entity);
    return $capitalise ? mb_strtoupper(mb_substr($word, 0, 1)) . mb_substr($word, 1) : $word;
}

/** Capitalised form, for headings and buttons. */
function vocab_uc($entity, $plural = false)
{
    return vocab($entity, $plural, true);
}

function has_secondary()
{
    $spec = site('profile.portal.secondary_record');
    return is_array($spec) && !empty($spec['singular']);
}

/** Entity key in the vocabulary for a records.kind value. */
function kind_entity($kind)
{
    return $kind === 'secondary' ? 'secondary_record' : 'record';
}

function record_fields($kind)
{
    $fields = site('profile.portal.' . kind_entity($kind) . '.fields', array());
    return is_array($fields) ? $fields : array();
}

function record_statuses($kind)
{
    $statuses = site('profile.portal.' . kind_entity($kind) . '.statuses', array());
    return is_array($statuses) ? $statuses : array();
}

function customer_fields()
{
    $fields = site('profile.portal.customer.fields', array());
    return is_array($fields) ? $fields : array();
}

/** "MRN-13882927" when the number already carries the label, otherwise "Client no. C-10293". */
function customer_ref($customer)
{
    $label = (string)site('profile.portal.customer.id_label', '');
    $number = (string)$customer['customer_no'];
    if ($label === '' || stripos($number, $label) === 0) {
        return $number;
    }
    return $label . ' ' . $number;
}

function tax_id_label($type)
{
    return $type === 'business' ? 'Tax ID (EIN)' : 'Social Security number';
}

function a_or_an($word)
{
    return preg_match('/^[aeiou]/i', (string)$word) ? 'an' : 'a';
}

/* ---- Theme ------------------------------------------------------------ */

function theme_color($key, $fallback)
{
    $value = site('company.theme.' . $key, $fallback);
    return preg_match('/^#[0-9a-fA-F]{6}$/', (string)$value) ? $value : $fallback;
}

function theme_font($key, $fallback)
{
    $value = (string)site('company.theme.' . $key, $fallback);
    $value = preg_replace('/[^A-Za-z0-9 ,\'"\-]/', '', $value);
    return $value !== '' ? $value : $fallback;
}

function hex_rgb($hex)
{
    $hex = ltrim($hex, '#');
    return array(hexdec(substr($hex, 0, 2)), hexdec(substr($hex, 2, 2)), hexdec(substr($hex, 4, 2)));
}

/** Blend two colours; $weight is the share of $b. */
function color_mix($a, $b, $weight)
{
    $x = hex_rgb($a);
    $y = hex_rgb($b);
    $out = '#';
    for ($i = 0; $i < 3; $i++) {
        $out .= str_pad(dechex((int)round($x[$i] * (1 - $weight) + $y[$i] * $weight)), 2, '0', STR_PAD_LEFT);
    }
    return $out;
}

function color_luminance($hex)
{
    $rgb = hex_rgb($hex);
    $lin = array();
    foreach ($rgb as $c) {
        $c = $c / 255;
        $lin[] = $c <= 0.03928 ? $c / 12.92 : pow(($c + 0.055) / 1.055, 2.4);
    }
    return 0.2126 * $lin[0] + 0.7152 * $lin[1] + 0.0722 * $lin[2];
}

function color_on($hex)
{
    return color_luminance($hex) > 0.30 ? '#111827' : '#ffffff';
}

function theme_css_vars()
{
    $primary = theme_color('primary', '#1D4ED8');
    $secondary = theme_color('secondary', '#1E3A8A');
    $accent = theme_color('accent', '#F59E0B');
    $background = theme_color('background', '#F6F8FB');
    $vars = array(
        '--primary' => $primary,
        '--primary-dark' => color_mix($primary, '#000000', 0.18),
        '--primary-soft' => color_mix($primary, '#ffffff', 0.90),
        '--primary-tint' => color_mix($primary, '#ffffff', 0.80),
        '--on-primary' => color_on($primary),
        '--secondary' => $secondary,
        '--secondary-deep' => color_mix($secondary, '#000000', 0.25),
        '--on-secondary' => color_on($secondary),
        '--accent' => $accent,
        '--accent-soft' => color_mix($accent, '#ffffff', 0.86),
        '--on-accent' => color_on($accent),
        '--bg' => $background,
        '--font-heading' => theme_font('font_heading', 'Georgia, serif'),
        '--font-body' => theme_font('font_body', 'system-ui, sans-serif'),
    );
    $css = ':root{';
    foreach ($vars as $k => $v) {
        $css .= $k . ':' . $v . ';';
    }
    return $css . '}';
}

/** Monogram logo generated from the company name. */
function logo_svg($size = 36, $variant = 'solid')
{
    $name = (string)site('company.name', 'Portal');
    $letters = initials($name);
    $seed = crc32($name);
    $primary = theme_color('primary', '#1D4ED8');
    $secondary = theme_color('secondary', '#1E3A8A');
    $accent = theme_color('accent', '#F59E0B');
    $fill = $variant === 'light' ? '#ffffff' : 'url(#lg' . $size . ')';
    $ink = $variant === 'light' ? $primary : color_on($primary);
    $corner = array(array(30, 10), array(10, 30), array(30, 30), array(10, 10));
    $pos = $corner[$seed % 4];
    $fontSize = strlen($letters) > 1 ? 15 : 19;
    $svg = '<svg class="logo-mark" width="' . (int)$size . '" height="' . (int)$size . '" viewBox="0 0 40 40" role="img" aria-label="'
        . e($name) . '" xmlns="http://www.w3.org/2000/svg">'
        . '<defs><linearGradient id="lg' . (int)$size . '" x1="0" y1="0" x2="1" y2="1">'
        . '<stop offset="0" stop-color="' . $primary . '"/><stop offset="1" stop-color="' . $secondary . '"/></linearGradient></defs>'
        . '<rect width="40" height="40" rx="10" fill="' . $fill . '"/>'
        . '<circle cx="' . $pos[0] . '" cy="' . $pos[1] . '" r="15" fill="#ffffff" opacity="' . ($variant === 'light' ? '0' : '0.10') . '"/>'
        . '<text x="20" y="' . ($fontSize > 15 ? 26.5 : 25.5) . '" text-anchor="middle" font-family="Georgia, \'Times New Roman\', serif" font-weight="700" font-size="'
        . $fontSize . '" letter-spacing="0.5" fill="' . $ink . '">' . e($letters) . '</text>'
        . '<circle cx="33" cy="7" r="3.2" fill="' . $accent . '"/>'
        . '</svg>';
    return $svg;
}
