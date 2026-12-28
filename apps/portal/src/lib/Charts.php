<?php
/**
 * Server-rendered SVG charts for the back-office dashboard.
 */

function chart_palette()
{
    return array('#257de0', '#f47230', '#00b894', '#f2a600', '#ee7fac', '#008a17', '#6a4ce2', '#ec4647');
}

function chart_nice_max($max)
{
    if ($max <= 0) {
        return 4;
    }
    $pow = pow(10, floor(log10($max)));
    foreach (array(1, 2, 2.5, 4, 5, 8, 10) as $m) {
        if ($max <= $m * $pow) {
            return $m * $pow;
        }
    }
    return 10 * $pow;
}

function chart_short($n)
{
    if ($n >= 1000000) {
        return rtrim(rtrim(number_format($n / 1000000, 1), '0'), '.') . 'M';
    }
    if ($n >= 1000) {
        return rtrim(rtrim(number_format($n / 1000, 1), '0'), '.') . 'k';
    }
    return (string)(round($n * 10) / 10);
}

function chart_legend($series)
{
    $colors = chart_palette();
    $html = '<ul class="chart-legend">';
    $i = 0;
    foreach ($series as $name => $_values) {
        $html .= '<li><span class="swatch" style="background:' . $colors[$i % 8] . '"></span>' . e($name) . '</li>';
        $i++;
    }
    return $html . '</ul>';
}

function chart_table($labels, $series, $prefix = '')
{
    $html = '<details class="chart-data"><summary>View data</summary><table class="table table-compact"><thead><tr><th></th>';
    foreach ($series as $name => $_values) {
        $html .= '<th class="num">' . e($name) . '</th>';
    }
    $html .= '</tr></thead><tbody>';
    foreach ($labels as $i => $label) {
        $html .= '<tr><td>' . e($label) . '</td>';
        foreach ($series as $values) {
            $v = isset($values[$i]) ? $values[$i] : 0;
            $html .= '<td class="num">' . e($prefix) . number_format($v, $prefix !== '' ? 2 : 0) . '</td>';
        }
        $html .= '</tr>';
    }
    return $html . '</tbody></table></details>';
}

function chart_axes($w, $h, $pad, $max, $prefix)
{
    $svg = '';
    $plotH = $h - $pad['t'] - $pad['b'];
    for ($i = 0; $i <= 4; $i++) {
        $value = $max * $i / 4;
        $y = $pad['t'] + $plotH - $plotH * $i / 4;
        $svg .= '<line x1="' . $pad['l'] . '" x2="' . ($w - $pad['r']) . '" y1="' . $y . '" y2="' . $y
            . '" stroke="' . ($i === 0 ? '#c9cfd8' : '#eceff3') . '" stroke-width="1"/>';
        $svg .= '<text x="' . ($pad['l'] - 8) . '" y="' . ($y + 4) . '" text-anchor="end" class="chart-tick">'
            . e($prefix . chart_short($value)) . '</text>';
    }
    return $svg;
}

/** Grouped vertical bars. $series = array('Name' => array(values...)), one value per label. */
function chart_bars($labels, $series, $prefix = '')
{
    $w = 640;
    $h = 260;
    $pad = array('t' => 14, 'r' => 10, 'b' => 30, 'l' => 52);
    $colors = chart_palette();
    $max = 0;
    foreach ($series as $values) {
        foreach ($values as $v) {
            $max = max($max, $v);
        }
    }
    $max = chart_nice_max($max);
    $plotW = $w - $pad['l'] - $pad['r'];
    $plotH = $h - $pad['t'] - $pad['b'];
    $groups = max(1, count($labels));
    $groupW = $plotW / $groups;
    $n = max(1, count($series));
    $barW = min(26, ($groupW * 0.62 - 2 * ($n - 1)) / $n);
    $svg = '<svg class="chart" viewBox="0 0 ' . $w . ' ' . $h . '" role="img" aria-label="Bar chart">';
    $svg .= chart_axes($w, $h, $pad, $max, $prefix);
    foreach ($labels as $gi => $label) {
        $groupX = $pad['l'] + $groupW * $gi + ($groupW - ($barW * $n + 2 * ($n - 1))) / 2;
        $si = 0;
        foreach ($series as $name => $values) {
            $v = isset($values[$gi]) ? (float)$values[$gi] : 0;
            $bh = $max > 0 ? $plotH * $v / $max : 0;
            $x = $groupX + $si * ($barW + 2);
            $y = $pad['t'] + $plotH - $bh;
            $r = min(4, $bh, $barW / 2);
            if ($bh > 0.5) {
                $d = 'M' . round($x, 1) . ' ' . round($y + $bh, 1) . ' V' . round($y + $r, 1) . ' Q' . round($x, 1) . ' ' . round($y, 1)
                    . ' ' . round($x + $r, 1) . ' ' . round($y, 1) . ' H' . round($x + $barW - $r, 1) . ' Q' . round($x + $barW, 1) . ' '
                    . round($y, 1) . ' ' . round($x + $barW, 1) . ' ' . round($y + $r, 1) . ' V' . round($y + $bh, 1) . ' Z';
                $svg .= '<path class="mark" d="' . $d . '" fill="' . $colors[$si % 8] . '"><title>' . e($label . ' · ' . $name . ': ' . $prefix
                    . number_format($v, $prefix !== '' ? 2 : 0)) . '</title></path>';
            }
            $si++;
        }
        $svg .= '<text x="' . round($pad['l'] + $groupW * $gi + $groupW / 2, 1) . '" y="' . ($h - 9)
            . '" text-anchor="middle" class="chart-tick">' . e($label) . '</text>';
    }
    $svg .= '</svg>';
    return '<div class="chart-wrap">' . (count($series) > 1 ? chart_legend($series) : '') . $svg
        . chart_table($labels, $series, $prefix) . '</div>';
}

/** Multi-series line chart over evenly spaced labels. */
function chart_lines($labels, $series)
{
    $w = 640;
    $h = 240;
    $pad = array('t' => 14, 'r' => 14, 'b' => 30, 'l' => 40);
    $colors = chart_palette();
    $max = 0;
    foreach ($series as $values) {
        foreach ($values as $v) {
            $max = max($max, $v);
        }
    }
    $max = chart_nice_max($max);
    $plotW = $w - $pad['l'] - $pad['r'];
    $plotH = $h - $pad['t'] - $pad['b'];
    $count = count($labels);
    $step = $count > 1 ? $plotW / ($count - 1) : 0;
    $svg = '<svg class="chart" viewBox="0 0 ' . $w . ' ' . $h . '" role="img" aria-label="Line chart">';
    $svg .= chart_axes($w, $h, $pad, $max, '');
    $every = $count > 8 ? 2 : 1;
    foreach ($labels as $i => $label) {
        if (($count - 1 - $i) % $every === 0) {
            $svg .= '<text x="' . round($pad['l'] + $step * $i, 1) . '" y="' . ($h - 9) . '" text-anchor="'
                . ($i === $count - 1 ? 'end' : ($i === 0 ? 'start' : 'middle')) . '" class="chart-tick">' . e($label) . '</text>';
        }
    }
    $si = 0;
    foreach ($series as $name => $values) {
        $points = array();
        foreach ($labels as $i => $_label) {
            $v = isset($values[$i]) ? (float)$values[$i] : 0;
            $points[] = array(round($pad['l'] + $step * $i, 1), round($pad['t'] + $plotH - ($max > 0 ? $plotH * $v / $max : 0), 1), $v);
        }
        $d = '';
        foreach ($points as $i => $p) {
            $d .= ($i === 0 ? 'M' : ' L') . $p[0] . ' ' . $p[1];
        }
        $svg .= '<path d="' . $d . '" fill="none" stroke="' . $colors[$si % 8] . '" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/>';
        foreach ($points as $i => $p) {
            $last = $i === count($points) - 1;
            $svg .= '<circle class="mark dot" cx="' . $p[0] . '" cy="' . $p[1] . '" r="' . ($last ? 4 : 3) . '" fill="' . $colors[$si % 8]
                . '" stroke="#ffffff" stroke-width="2"><title>' . e($labels[$i] . ' · ' . $name . ': ' . number_format($p[2])) . '</title></circle>';
        }
        $si++;
    }
    $svg .= '</svg>';
    return '<div class="chart-wrap">' . chart_legend($series) . $svg . chart_table($labels, $series) . '</div>';
}

/** Donut with a centre total and a legend that carries the counts. $segments = array('Label' => count). */
function chart_donut($segments, $centreLabel)
{
    $colors = chart_palette();
    $total = array_sum($segments);
    $r = 54;
    $circumference = 2 * M_PI * $r;
    $svg = '<svg class="chart chart-donut" viewBox="0 0 160 160" role="img" aria-label="Breakdown chart">';
    $svg .= '<circle cx="80" cy="80" r="' . $r . '" fill="none" stroke="#eceff3" stroke-width="20"/>';
    $offset = 0;
    $i = 0;
    $legend = '<ul class="chart-legend chart-legend-rows">';
    foreach ($segments as $label => $value) {
        $share = $total > 0 ? $value / $total : 0;
        $len = $circumference * $share;
        $gap = $share > 0 && $share < 1 ? 2 : 0;
        if ($len > 0) {
            $svg .= '<circle class="mark" cx="80" cy="80" r="' . $r . '" fill="none" stroke="' . $colors[$i % 8] . '" stroke-width="20" stroke-dasharray="'
                . round(max(0.1, $len - $gap), 2) . ' ' . round($circumference - max(0.1, $len - $gap), 2) . '" stroke-dashoffset="' . round(-$offset, 2)
                . '" transform="rotate(-90 80 80)"><title>' . e($label . ': ' . number_format($value) . ' (' . round($share * 100) . '%)') . '</title></circle>';
        }
        $legend .= '<li><span class="swatch" style="background:' . $colors[$i % 8] . '"></span><span class="name">' . e($label)
            . '</span><span class="value">' . number_format($value) . '</span><span class="share">' . round($share * 100) . '%</span></li>';
        $offset += $len;
        $i++;
    }
    $svg .= '<text x="80" y="78" text-anchor="middle" class="chart-total">' . number_format($total) . '</text>';
    $svg .= '<text x="80" y="96" text-anchor="middle" class="chart-tick">' . e($centreLabel) . '</text></svg>';
    return '<div class="chart-wrap chart-split">' . $svg . $legend . '</ul></div>';
}
