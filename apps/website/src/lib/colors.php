<?php
/**
 * Colour maths for the theme: everything in the stylesheet is derived from the
 * four brand colors in the site data.
 */

function color_rgb($hex)
{
    $hex = ltrim((string) $hex, '#');
    if (!preg_match('/^[0-9a-fA-F]{6}$/', $hex)) {
        $hex = '000000';
    }
    return array(hexdec(substr($hex, 0, 2)), hexdec(substr($hex, 2, 2)), hexdec(substr($hex, 4, 2)));
}

function color_hex($r, $g, $b)
{
    return sprintf('#%02x%02x%02x', max(0, min(255, round($r))), max(0, min(255, round($g))), max(0, min(255, round($b))));
}

/** Blend $amount (0..1) of $b into $a. */
function color_mix($a, $b, $amount)
{
    $x = color_rgb($a);
    $y = color_rgb($b);
    return color_hex(
        $x[0] + ($y[0] - $x[0]) * $amount,
        $x[1] + ($y[1] - $x[1]) * $amount,
        $x[2] + ($y[2] - $x[2]) * $amount
    );
}

function color_luminance($hex)
{
    $out = array();
    foreach (color_rgb($hex) as $c) {
        $c = $c / 255;
        $out[] = $c <= 0.03928 ? $c / 12.92 : pow(($c + 0.055) / 1.055, 2.4);
    }
    return 0.2126 * $out[0] + 0.7152 * $out[1] + 0.0722 * $out[2];
}

function color_contrast($a, $b)
{
    $la = color_luminance($a);
    $lb = color_luminance($b);
    if ($la < $lb) {
        list($la, $lb) = array($lb, $la);
    }
    return ($la + 0.05) / ($lb + 0.05);
}

/** Text colour to use on top of the given background. */
function color_on($hex, $dark = '#10151c')
{
    return color_contrast($hex, '#ffffff') >= 3.2 ? '#ffffff' : $dark;
}

/** Darken until the colour reaches at least the given contrast on white. */
function color_readable($hex, $on = '#ffffff', $target = 4.5)
{
    $out = $hex;
    for ($i = 0; $i < 12 && color_contrast($out, $on) < $target; $i++) {
        $out = color_mix($out, '#000000', 0.12);
    }
    return $out;
}

function color_rgb_csv($hex)
{
    return implode(', ', color_rgb($hex));
}

function theme_resolve($theme)
{
    $defaults = array(
        'primary'      => '#1d4ed8',
        'secondary'    => '#0f172a',
        'accent'       => '#f59e0b',
        'background'   => '#f8fafc',
        'style'        => 'clean',
        'hero_pattern' => 'waves',
        'font_heading' => "Georgia, 'Times New Roman', serif",
        'font_body'    => "'Segoe UI', system-ui, -apple-system, Roboto, 'Helvetica Neue', Arial, sans-serif",
    );
    $t = array_merge($defaults, is_array($theme) ? $theme : array());

    foreach (array('primary', 'secondary', 'accent', 'background') as $key) {
        if (!preg_match('/^#[0-9a-fA-F]{6}$/', (string) $t[$key])) {
            $t[$key] = $defaults[$key];
        }
    }
    if (!in_array($t['style'], array('clean', 'corporate', 'industrial', 'warm', 'tech'), true)) {
        $t['style'] = $defaults['style'];
    }
    if (!in_array($t['hero_pattern'], array('waves', 'grid', 'dots', 'diagonal', 'circuit', 'topo'), true)) {
        $t['hero_pattern'] = $defaults['hero_pattern'];
    }
    foreach (array('font_heading', 'font_body') as $key) {
        $t[$key] = trim(preg_replace('/[^A-Za-z0-9 ,\'"_-]/', '', (string) $t[$key]));
        if ($t[$key] === '') {
            $t[$key] = $defaults[$key];
        }
    }

    // A dark neutral derived from the secondary colour, used for the footer and dark heroes.
    $deep = $t['secondary'];
    for ($i = 0; $i < 10 && color_luminance($deep) > 0.035; $i++) {
        $deep = color_mix($deep, '#000000', 0.18);
    }

    $t['vars'] = array(
        'primary'        => $t['primary'],
        'primary-rgb'    => color_rgb_csv($t['primary']),
        'primary-ink'    => color_on($t['primary']),
        'primary-strong' => color_mix($t['primary'], '#000000', 0.16),
        'secondary'      => $t['secondary'],
        'secondary-ink'  => color_on($t['secondary']),
        'accent'         => $t['accent'],
        'accent-rgb'     => color_rgb_csv($t['accent']),
        'accent-ink'     => color_on($t['accent']),
        'accent-strong'  => color_mix($t['accent'], '#000000', 0.12),
        'accent-text'    => color_readable($t['accent'], '#ffffff', 4.5),
        'bg'             => $t['background'],
        'tint'           => color_mix($t['primary'], '#ffffff', 0.93),
        'tint-2'         => color_mix($t['primary'], '#ffffff', 0.86),
        'accent-tint'    => color_mix($t['accent'], '#ffffff', 0.88),
        'link'           => color_readable($t['primary'], $t['background'], 4.5),
        'heading'        => color_luminance($t['secondary']) < 0.12 ? color_mix($t['secondary'], '#000000', 0.25) : '#111827',
        'deep'           => $deep,
        'deep-2'         => color_mix($deep, $t['primary'], 0.22),
        'deep-rgb'       => color_rgb_csv($deep),
        'on-deep-accent' => color_contrast($t['accent'], $deep) >= 3 ? $t['accent'] : color_mix($t['accent'], '#ffffff', 0.6),
        'font-heading'   => $t['font_heading'],
        'font-body'      => $t['font_body'],
    );

    return $t;
}

function theme_css_vars($theme)
{
    $css = ':root{';
    foreach ($theme['vars'] as $name => $value) {
        $css .= '--' . $name . ':' . $value . ';';
    }
    return $css . '}';
}

/** Stable colour for a person's initials badge. */
function avatar_color($seed)
{
    $hue = abs(crc32((string) $seed)) % 360;
    return 'hsl(' . $hue . ', 42%, 40%)';
}
