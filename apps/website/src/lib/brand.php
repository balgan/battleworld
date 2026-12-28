<?php
/**
 * Brand assets rendered as inline SVG: logo mark, wordmark, favicon,
 * people badges and the decorative hero backgrounds.
 */

function initials($name, $max = 2)
{
    $words = preg_split('/[\s\-]+/', trim((string) $name), -1, PREG_SPLIT_NO_EMPTY);
    $skip = array('of', 'the', 'and', '&', 'for');
    $letters = array();
    foreach ($words as $word) {
        if (in_array(strtolower($word), $skip, true)) {
            continue;
        }
        if (preg_match('/^[^\p{L}\p{N}]*([\p{L}\p{N}])/u', $word, $m)) {
            $letters[] = function_exists('mb_strtoupper') ? mb_strtoupper($m[1], 'UTF-8') : strtoupper($m[1]);
        }
    }
    if (count($letters) > $max) {
        $letters = array($letters[0], $letters[count($letters) - 1]);
    }
    return implode('', $letters);
}

function brand_monogram()
{
    global $company;
    $words = preg_split('/\s+/', trim(arr($company, 'name', 'Company')), -1, PREG_SPLIT_NO_EMPTY);
    $letters = '';
    foreach (array_slice($words, 0, 2) as $word) {
        $letters .= initials($word, 1);
    }
    return $letters !== '' ? $letters : 'B';
}

function logo_shape($style)
{
    switch ($style) {
        case 'corporate':
            return '<path d="M20 1.500 36.500 6.500V20c0 9-6.800 15.600-16.500 18.500C10.300 35.600 3.500 29 3.500 20V6.500z"/>';
        case 'industrial':
            return '<path d="M20 1.500 36.500 11v18L20 38.500 3.500 29V11z"/>';
        case 'warm':
            return '<circle cx="20" cy="20" r="18.500"/>';
        case 'tech':
            return '<path d="M10.500 2H28l10 10v17.500A8.500 8.500 0 0 1 29.500 38h-19A8.500 8.500 0 0 1 2 29.500v-19A8.500 8.500 0 0 1 10.500 2z"/>';
        default:
            return '<rect x="2" y="2" width="36" height="36" rx="11"/>';
    }
}

/** Square brand mark. $standalone embeds literal colors so the SVG works outside the page. */
function logo_mark($size = 40, $standalone = false, $class = 'logo__mark')
{
    global $theme;
    $v = $theme['vars'];
    $fill   = $standalone ? $v['primary'] : 'var(--primary)';
    $ink    = $standalone ? $v['primary-ink'] : 'var(--primary-ink)';
    $accent = $standalone ? $v['accent'] : 'var(--accent)';
    $font   = $standalone ? "Georgia, 'Times New Roman', serif" : 'var(--font-heading)';
    $mono   = brand_monogram();
    $fs     = strlen($mono) > 1 ? 15 : 19;

    $svg  = '<svg class="' . $class . '" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="' . (int) $size . '" height="' . (int) $size . '" role="img" aria-hidden="true">';
    $svg .= '<g fill="' . $fill . '">' . logo_shape($theme['style']) . '</g>';
    $svg .= '<text x="20" y="' . (strlen($mono) > 1 ? 23.500 : 25) . '" text-anchor="middle" font-family="' . e($font) . '" font-size="' . $fs . '" font-weight="700" letter-spacing="-.3" fill="' . $ink . '">' . e($mono) . '</text>';
    $svg .= '<rect x="13" y="27.500" width="14" height="2.400" rx="1.200" fill="' . $accent . '"/>';
    $svg .= '</svg>';
    return $svg;
}

/** Company name split for the wordmark: first word carries the weight. */
function brand_words()
{
    global $company;
    $name = trim(arr($company, 'name', 'Company'));
    $pos = strpos($name, ' ');
    if ($pos === false) {
        return array($name, '');
    }
    return array(substr($name, 0, $pos), trim(substr($name, $pos + 1)));
}

function logo_html($class = '')
{
    list($first, $rest) = brand_words();
    $html  = '<span class="logo ' . $class . '">' . logo_mark(40);
    $html .= '<span class="logo__word"><b>' . e($first) . '</b>';
    if ($rest !== '') {
        $html .= ' <span>' . e($rest) . '</span>';
    }
    return $html . '</span></span>';
}

/** Full lock-up (mark plus wordmark) as a self-contained SVG file. */
function logo_svg_file()
{
    global $theme;
    list($first, $rest) = brand_words();
    $v = $theme['vars'];
    $w1 = strlen($first) * 13.200;
    $w2 = $rest !== '' ? strlen($rest) * 11.600 + 8 : 0;
    $width = (int) ceil(52 + $w1 + $w2 + 8);

    $inner = preg_replace('/^<svg[^>]*>|<\/svg>$/', '', logo_mark(40, true, 'mark'));
    $svg  = '<?xml version="1.0" encoding="UTF-8"?>' . "\n";
    $svg .= '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ' . $width . ' 40" width="' . ($width * 2) . '" height="80" role="img" aria-label="' . e($first . ' ' . $rest) . '">';
    $svg .= $inner;
    $svg .= '<text x="52" y="27.500" font-family="Georgia, \'Times New Roman\', serif" font-size="22" font-weight="700" fill="' . $v['heading'] . '" textLength="' . round($w1) . '" lengthAdjust="spacingAndGlyphs">' . e($first) . '</text>';
    if ($rest !== '') {
        $svg .= '<text x="' . round(52 + $w1 + 8) . '" y="27.500" font-family="Georgia, \'Times New Roman\', serif" font-size="22" font-weight="400" fill="' . $v['primary'] . '" textLength="' . round($w2 - 8) . '" lengthAdjust="spacingAndGlyphs">' . e($rest) . '</text>';
    }
    return $svg . '</svg>';
}

function favicon_svg()
{
    return '<?xml version="1.0" encoding="UTF-8"?>' . "\n" . logo_mark(64, true, 'favicon');
}

function avatar($name, $class = '')
{
    return '<span class="avatar ' . $class . '" style="background:' . avatar_color($name) . '" aria-hidden="true">'
        . e(initials($name)) . '</span>';
}

// ---------------------------------------------------------------------------
// Hero backgrounds
// ---------------------------------------------------------------------------

function hero_pattern($name, $id = 'hp')
{
    $open = '<svg class="pattern pattern--' . e($name) . '" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1440 640" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">';
    $fade = '<defs><linearGradient id="' . $id . '-g" x1="0" y1="1" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".45" stop-color="#fff" stop-opacity=".25"/><stop offset="1" stop-color="#fff" stop-opacity="1"/></linearGradient>'
          . '<mask id="' . $id . '-m"><rect width="1440" height="640" fill="url(#' . $id . '-g)"/></mask>';

    switch ($name) {
        case 'grid':
            $body = $fade
                . '<pattern id="' . $id . '-p" width="56" height="56" patternUnits="userSpaceOnUse"><path d="M56 0H0v56" fill="none" stroke="currentColor" stroke-width="1"/></pattern></defs>'
                . '<g mask="url(#' . $id . '-m)"><rect width="1440" height="640" fill="url(#' . $id . '-p)"/>'
                . '<g fill="currentColor" opacity=".35"><rect x="1008" y="112" width="56" height="56"/><rect x="1176" y="224" width="56" height="56"/><rect x="896" y="336" width="56" height="56"/><rect x="1288" y="56" width="56" height="56"/><rect x="1120" y="448" width="56" height="56"/><rect x="728" y="168" width="56" height="56"/></g></g>';
            break;

        case 'dots':
            $body = $fade
                . '<pattern id="' . $id . '-p" width="26" height="26" patternUnits="userSpaceOnUse"><circle cx="13" cy="13" r="1.800" fill="currentColor"/></pattern></defs>'
                . '<g mask="url(#' . $id . '-m)"><rect width="1440" height="640" fill="url(#' . $id . '-p)"/></g>'
                . '<circle cx="1260" cy="90" r="210" fill="currentColor" opacity=".16"/><circle cx="1040" cy="560" r="130" fill="currentColor" opacity=".12"/>'
                . '<circle cx="180" cy="610" r="90" fill="currentColor" opacity=".1"/>';
            break;

        case 'diagonal':
            $body = $fade
                . '<pattern id="' . $id . '-p" width="22" height="22" patternUnits="userSpaceOnUse" patternTransform="rotate(-32)"><rect width="2" height="22" fill="currentColor"/></pattern></defs>'
                . '<polygon points="980,0 1440,0 1440,640 640,640" fill="currentColor" opacity=".14"/>'
                . '<polygon points="1180,0 1440,0 1440,640 840,640" fill="currentColor" opacity=".16"/>'
                . '<g mask="url(#' . $id . '-m)"><rect width="1440" height="640" fill="url(#' . $id . '-p)" opacity=".8"/></g>';
            break;

        case 'circuit':
            $body = $fade
                . '<pattern id="' . $id . '-p" width="180" height="180" patternUnits="userSpaceOnUse">'
                . '<path d="M0 45h52l22 22h46l22-22h38M90 0v34M90 180v-52l-24-24H30M0 135h30M150 180v-36l30-30M150 0v45M30 0v20" fill="none" stroke="currentColor" stroke-width="1.300"/>'
                . '<g fill="currentColor"><circle cx="90" cy="34" r="4"/><circle cx="30" cy="104" r="4"/><circle cx="30" cy="20" r="3"/><circle cx="150" cy="144" r="3"/></g>'
                . '<g fill="none" stroke="currentColor" stroke-width="1.300"><circle cx="30" cy="135" r="4.500"/><circle cx="120" cy="67" r="4.500"/></g>'
                . '</pattern></defs>'
                . '<g mask="url(#' . $id . '-m)"><rect width="1440" height="640" fill="url(#' . $id . '-p)"/></g>';
            break;

        case 'topo':
            $body = '<g fill="none" stroke="currentColor" stroke-width="1.300">'
                . topo_rings(1130, 170, 44, 13, 0.4) . topo_rings(210, 640, 40, 9, 2.1) . '</g>';
            break;

        default: // waves
            $body = '<path d="M0 300C230 220 470 380 720 310s470-110 720-30" fill="none" stroke="currentColor" stroke-width="1.500" opacity=".55"/>'
                . '<path d="M0 360C260 290 500 440 760 370s440-100 680-40" fill="none" stroke="currentColor" stroke-width="1.500" opacity=".35"/>'
                . '<path d="M0 440c240-80 480 80 720 10s480-100 720-20v210H0z" fill="currentColor" opacity=".22"/>'
                . '<path d="M0 510c200-60 520 60 760 0s460-70 680 0v130H0z" fill="currentColor" opacity=".3"/>'
                . '<path d="M0 575c260-50 520 50 800 0s440-50 640-10v75H0z" fill="currentColor" opacity=".45"/>';
            break;
    }
    return $open . $body . '</svg>';
}

/** Concentric contour lines around a point, wobbling the same way on every ring. */
function topo_rings($cx, $cy, $step, $count, $phase)
{
    $out = '';
    $points = 28;
    for ($k = 1; $k <= $count; $k++) {
        $radius = $step * $k;
        $pts = array();
        for ($i = 0; $i < $points; $i++) {
            $a = 2 * M_PI * $i / $points;
            $wobble = 1 + 0.170 * sin(2 * $a + $phase) + 0.090 * sin(3 * $a + $phase * 2.300 + $k * 0.110)
                + 0.050 * sin(5 * $a + $phase * 0.700 + $k * 0.230);
            $pts[] = array($cx + cos($a) * $radius * $wobble * 1.250, $cy + sin($a) * $radius * $wobble);
        }
        $d = '';
        for ($i = 0; $i < $points; $i++) {
            $p0 = $pts[$i];
            $p1 = $pts[($i + 1) % $points];
            $mx = ($p0[0] + $p1[0]) / 2;
            $my = ($p0[1] + $p1[1]) / 2;
            if ($i === 0) {
                $start = $pts[$points - 1];
                $d .= sprintf('M%.1F %.1F', ($start[0] + $p0[0]) / 2, ($start[1] + $p0[1]) / 2);
            }
            $d .= sprintf('Q%.1F %.1F %.1F %.1F', $p0[0], $p0[1], $mx, $my);
        }
        $out .= '<path d="' . $d . 'z" opacity="' . sprintf('%.2F', max(0.25, 1 - $k * 0.050)) . '"/>';
    }
    return $out;
}

/** Abstract street-map tile for a location card (no third-party map embeds). */
function map_tile($seed)
{
    $h = abs(crc32((string) $seed));
    $a = 20 + $h % 50;
    $b = 150 + ($h >> 3) % 60;
    $c = 60 + ($h >> 6) % 40;
    $d = 40 + ($h >> 9) % 30;
    $px = 150 + ($h >> 12) % 100;
    $py = 60 + ($h >> 15) % 50;

    $svg  = '<svg class="map-tile" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 180" preserveAspectRatio="xMidYMid slice" aria-hidden="true" focusable="false">';
    $svg .= '<rect width="400" height="180" fill="var(--tint)"/>';
    $svg .= '<path d="M-10 ' . (130 - $d / 3) . 'C80 ' . (150 - $d) . ' 150 ' . (175 - $d / 2) . ' 240 ' . (150 - $d / 2) . 'S360 ' . (110 - $d / 4) . ' 410 ' . (140 - $d / 3) . 'V190H-10z" fill="var(--tint-2)"/>';
    $svg .= '<g stroke="#fff" stroke-linecap="round" fill="none">';
    $svg .= '<path stroke-width="9" d="M-10 ' . $c . 'L410 ' . ($c + 26) . '"/>';
    $svg .= '<path stroke-width="9" d="M' . ($b + 40) . ' -10L' . ($b - 10) . ' 190"/>';
    $svg .= '<path stroke-width="5" d="M' . $a . ' -10L' . ($a + 46) . ' 190M-10 ' . ($c + 62) . 'L410 ' . ($c + 78) . 'M' . ($b + 130) . ' -10L' . ($b + 104) . ' 190M-10 ' . ($c - 34) . 'L410 ' . ($c - 22) . '"/>';
    $svg .= '<path stroke-width="3" d="M' . ($a + 70) . ' -10L' . ($a + 92) . ' 190M' . ($b - 60) . ' -10L' . ($b - 84) . ' 190"/>';
    $svg .= '</g>';
    $svg .= '<g transform="translate(' . $px . ' ' . $py . ')"><ellipse cx="0" cy="26" rx="9" ry="3" fill="rgba(0,0,0,.18)"/>'
          . '<path d="M0 26s-13-11.500-13-21.500a13 13 0 0 1 26 0C13 14.500 0 26 0 26z" fill="var(--primary)"/><circle cx="0" cy="4.500" r="4.600" fill="#fff"/></g>';
    return $svg . '</svg>';
}
