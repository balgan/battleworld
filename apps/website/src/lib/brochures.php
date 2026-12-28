<?php
/**
 * Downloadable company documents (overview, services guide, press kit).
 *
 * The PDFs are rendered from the site data and cached in the documents
 * directory, so marketing never has to upload a new brochure when an address
 * or a service description changes.
 */

require_once APP_ROOT . '/src/lib/pdf.php';

class BrochureWriter extends PdfDocument
{
    public $y = 0;
    public $left = 56;
    public $right = 556;

    protected $primary;
    protected $accent;
    protected $deep;
    protected $footer;
    protected $brand;

    public function __construct($brand, $footer, $primary, $accent, $deep)
    {
        $this->brand = $brand;
        $this->footer = $footer;
        $this->primary = $primary;
        $this->accent = $accent;
        $this->deep = $deep;
    }

    public function cover($title, $subtitle)
    {
        $this->addPage();
        $this->rect(0, 0, self::WIDTH, 168, $this->deep);
        $this->rect(0, 168, self::WIDTH, 6, $this->accent);
        $this->text($this->left, 72, $this->brand, 28, true, '#ffffff');
        $this->text($this->left, 104, $title, 15, false, '#ffffff');
        $y = 130;
        foreach ($this->wrap($subtitle, 10.500, 470) as $line) {
            $this->text($this->left, $y, $line, 10.500, false, '#d9dee5');
            $y += 14;
        }
        $this->y = 212;
    }

    protected function finishPage()
    {
        $this->line($this->left, 742, $this->right, 742, '#c9ced6', 0.600);
        $label = 'Page ' . $this->pageNumber();
        $room = $this->right - $this->left - $this->textWidth($label, 7.500) - 18;

        // Use the longest footer line that leaves room for the page number.
        $footer = '';
        foreach ((array) $this->footer as $candidate) {
            $footer = $candidate;
            if ($this->textWidth($candidate, 7.500) <= $room) {
                break;
            }
        }
        $this->text($this->left, 757, $footer, 7.500, false, '#6b7280');
        $this->text($this->right - $this->textWidth($label, 7.500), 757, $label, 7.500, false, '#6b7280');
    }

    public function need($height)
    {
        if ($this->y + $height <= 722) {
            return;
        }
        $this->finishPage();
        $this->addPage();
        $this->rect(0, 0, self::WIDTH, 34, $this->deep);
        $this->text($this->left, 22, $this->brand, 9.500, true, '#ffffff');
        $this->y = 76;
    }

    public function heading($text)
    {
        $this->need(64);
        $this->y += 10;
        $this->text($this->left, $this->y, $text, 14.500, true, $this->primary);
        $this->y += 8;
        $this->rect($this->left, $this->y, 34, 2.500, $this->accent);
        $this->y += 22;
    }

    public function subheading($text)
    {
        $this->need(44);
        $this->y += 4;
        $this->text($this->left, $this->y, $text, 11.500, true, '#111827');
        $this->y += 16;
    }

    public function paragraph($text, $size = 10.500, $color = '#374151', $indent = 0)
    {
        $leading = $size * 1.450;
        foreach ($this->wrap($text, $size, $this->right - $this->left - $indent) as $line) {
            $this->need($leading);
            $this->text($this->left + $indent, $this->y, $line, $size, false, $color);
            $this->y += $leading;
        }
        $this->y += 7;
    }

    public function bullet($text)
    {
        $first = true;
        foreach ($this->wrap($text, 10.500, $this->right - $this->left - 16) as $line) {
            $this->need(15.200);
            if ($first) {
                $this->rect($this->left + 2, $this->y - 6, 4, 4, $this->accent);
                $first = false;
            }
            $this->text($this->left + 16, $this->y, $line, 10.500, false, '#374151');
            $this->y += 15.200;
        }
        $this->y += 3;
    }

    public function pair($label, $value, $column = 150)
    {
        $lines = $this->wrap($value, 10.500, $this->right - $this->left - $column);
        $this->need(max(1, count($lines)) * 15.200 + 6);
        $this->text($this->left, $this->y, $label, 9, true, '#6b7280');
        foreach ($lines as $line) {
            $this->text($this->left + $column, $this->y, $line, 10.500, false, '#111827');
            $this->y += 15.200;
        }
        $this->y += 2;
        $this->line($this->left, $this->y - 6, $this->right, $this->y - 6, '#e5e7eb', 0.500);
        $this->y += 6;
    }

    public function quote($text)
    {
        $lines = $this->wrap($text, 13, $this->right - $this->left - 44, true);
        $height = count($lines) * 19 + 28;
        $this->need($height + 10);
        $this->rect($this->left, $this->y - 12, $this->right - $this->left, $height, '#f3f4f6');
        $this->rect($this->left, $this->y - 12, 4, $height, $this->accent);
        $ty = $this->y + 12;
        foreach ($lines as $line) {
            $this->text($this->left + 20, $ty, $line, 13, true, '#111827');
            $ty += 19;
        }
        $this->y += $height + 10;
    }

    public function finish()
    {
        $this->finishPage();
        return $this->output();
    }
}

function brochure_catalog()
{
    return array(
        'company-overview.pdf' => 'Company overview',
        'services-guide.pdf'   => 'Services guide',
        'press-kit.pdf'        => 'Press kit',
    );
}

function brochure_writer($title)
{
    global $company, $theme;
    $hq = (array) arr($company, 'hq', array());
    $legal   = arr($company, 'legal_name', $company['name']);
    $address = arr($hq, 'street', '') . ', ' . arr($hq, 'city', '') . ', ' . arr($hq, 'state', '') . ' ' . arr($hq, 'zip', '');
    $phone   = arr($hq, 'phone', '');
    $web     = preg_replace('#^https?://#', '', BASE_URL);
    $footer  = array(
        implode('  |  ', array($legal, $address, $phone, $web)),
        implode('  |  ', array($legal, $address, $web)),
        implode('  |  ', array($legal, $phone, $web)),
        implode('  |  ', array($legal, $web)),
        $legal,
    );
    $pdf = new BrochureWriter($company['name'], $footer, color_readable($theme['primary'], '#ffffff', 4.500), $theme['accent'], $theme['vars']['deep']);
    $pdf->title = $company['name'] . ' - ' . $title;
    $pdf->author = arr($company, 'legal_name', $company['name']);
    return $pdf;
}

function brochure_render($file)
{
    global $company, $profile;
    $hq = (array) arr($company, 'hq', array());
    $catalog = brochure_catalog();
    $pdf = brochure_writer($catalog[$file]);

    if ($file === 'company-overview.pdf') {
        $pdf->cover('Company overview', arr($company, 'tagline', '') . ' ' . arr($company, 'description', ''));
        $pdf->heading('Who we are');
        foreach ((array) arr($company, 'about_long', array()) as $paragraph) {
            $pdf->paragraph($paragraph);
        }
        $pdf->heading('Our mission');
        $pdf->quote(arr($company, 'mission', ''));
        $pdf->heading('At a glance');
        $pdf->pair('FOUNDED', (string) arr($company, 'founded', ''));
        $pdf->pair('HEADQUARTERS', arr($hq, 'city', '') . ', ' . state_name(arr($hq, 'state', '')));
        foreach ((array) arr($company, 'stats', array()) as $stat) {
            $pdf->pair(arr($stat, 'value', ''), ucfirst(arr($stat, 'label', '')));
        }
        $pdf->heading('What we do');
        foreach (services_all() as $s) {
            $pdf->bullet($s['name'] . ': ' . arr($s, 'summary', ''));
        }
        $pdf->heading('Our values');
        foreach ((array) arr($company, 'values', array()) as $value) {
            $pdf->bullet(arr($value, 'title', '') . '. ' . arr($value, 'text', ''));
        }
        $pdf->heading('Where to find us');
        foreach (offices_all() as $o) {
            $pdf->pair(strtoupper($o['is_hq'] ? 'Headquarters' : excerpt($o['name'], 36)), trim($o['street'] . ', ' . office_line($o), ', ') . ($o['phone'] !== '' ? '  |  ' . $o['phone'] : ''), 215);
        }
        $certs = (array) arr($company, 'certifications', array());
        if ($certs) {
            $pdf->heading('Certifications and accreditation');
            foreach ($certs as $cert) {
                $pdf->bullet($cert);
            }
        }
    } elseif ($file === 'services-guide.pdf') {
        $pdf->cover('Services guide', 'A closer look at what ' . $company['name'] . ' offers and how to get started.');
        $pdf->heading('Our services');
        $pdf->paragraph('This guide describes each of the services offered by ' . $company['name'] . '. To discuss any of them, call ' . arr($hq, 'phone', '') . ' or write to ' . arr($company, 'emails.info', '') . '.');
        foreach (services_all() as $i => $s) {
            $pdf->subheading(sprintf('%d. %s', $i + 1, $s['name']));
            $pdf->paragraph(arr($s, 'summary', ''), 10.500, '#111827');
            $pdf->paragraph(arr($s, 'description', ''));
        }
        $pdf->heading('Getting started');
        $pdf->bullet('Call us at ' . arr($hq, 'phone', '') . ' or send an inquiry at ' . preg_replace('#^https?://#', '', abs_url('/contact')) . '.');
        $pdf->bullet('We will connect you with the right team at the location that suits you.');
        $pdf->bullet('Existing ' . customer_word(true) . ' can manage everything online in ' . portal_name() . ' at ' . preg_replace('#^https?://#', '', portal_url()) . '.');
        $faqs = (array) arr($profile, 'faq', array());
        if ($faqs) {
            $pdf->heading('Frequently asked questions');
            foreach ($faqs as $f) {
                $pdf->subheading(arr($f, 'q', ''));
                $pdf->paragraph(arr($f, 'a', ''));
            }
        }
    } else {
        $pdf->cover('Press kit', 'Company fact sheet for journalists, analysts and partners. Published ' . fmt_date(site_today()) . '.');
        $pdf->heading('About ' . $company['name']);
        $pdf->paragraph(arr($company, 'description', '') . ' Founded in ' . arr($company, 'founded', '') . ', the company is headquartered in ' . arr($hq, 'city', '') . ', ' . state_name(arr($hq, 'state', '')) . '.');
        $pdf->heading('Key facts');
        $pdf->pair('LEGAL NAME', arr($company, 'legal_name', $company['name']));
        $pdf->pair('FOUNDED', (string) arr($company, 'founded', ''));
        $pdf->pair('HEADQUARTERS', arr($hq, 'street', '') . ', ' . arr($hq, 'city', '') . ', ' . arr($hq, 'state', '') . ' ' . arr($hq, 'zip', ''));
        $pdf->pair('LOCATIONS', (string) count(offices_all()));
        if (arr($company, 'employee_count')) {
            $pdf->pair('EMPLOYEES', number_format((int) $company['employee_count']));
        }
        foreach ((array) arr($company, 'stats', array()) as $stat) {
            $pdf->pair(arr($stat, 'value', ''), ucfirst(arr($stat, 'label', '')));
        }
        $pdf->heading('Leadership');
        foreach (people_executives() as $p) {
            $pdf->pair(strtoupper(excerpt($p['title'], 40)), $p['name'], 230);
        }
        $pdf->heading('Recent announcements');
        foreach (news_all() as $n) {
            $pdf->bullet(fmt_date($n['date'], 'M j, Y') . ': ' . $n['title']);
        }
        $pdf->heading('Media contact');
        $pdf->pair('EMAIL', arr($company, 'emails.press', ''));
        $pdf->pair('PHONE', arr($hq, 'phone', ''));
        $pdf->pair('NEWSROOM', preg_replace('#^https?://#', '', abs_url('/news')));
        $pdf->heading('Using our name');
        $pdf->paragraph('Please refer to the company as "' . $company['name'] . '" on first mention. The logo is available as an SVG file from ' . preg_replace('#^https?://#', '', abs_url('/logo.svg')) . ' and should not be altered or recolored.');
    }
    return $pdf->finish();
}

/**
 * Make sure the standard documents exist in the documents directory and are
 * newer than the site data they were rendered from.
 */
function brochures_refresh()
{
    if (!is_dir(DOCUMENT_DIR)) {
        @mkdir(DOCUMENT_DIR, 0775, true);
    }
    if (!is_dir(DOCUMENT_DIR) || !is_writable(DOCUMENT_DIR)) {
        return;
    }
    $stamp = md5(SITE_DATA_FILE . '|' . @filemtime(SITE_DATA_FILE) . '|' . @filesize(SITE_DATA_FILE));
    $stamp_file = DOCUMENT_DIR . '/.rendered';
    $current = is_file($stamp_file) ? trim((string) file_get_contents($stamp_file)) : '';
    foreach (brochure_catalog() as $file => $label) {
        $path = DOCUMENT_DIR . '/' . $file;
        if (!is_file($path) || $current !== $stamp) {
            file_put_contents($path, brochure_render($file), LOCK_EX);
        }
    }
    if ($current !== $stamp) {
        file_put_contents($stamp_file, $stamp, LOCK_EX);
    }
}
