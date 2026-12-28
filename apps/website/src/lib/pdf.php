<?php
/**
 * Minimal PDF writer for the downloadable brochures.
 * Letter-size pages, the two built-in Helvetica faces, text, rules and filled boxes.
 * Coordinates are in points from the top-left corner.
 */
class PdfDocument
{
    const WIDTH = 612;
    const HEIGHT = 792;

    public $title = '';
    public $author = '';

    protected $pages = array();
    protected $buffer = '';
    protected $open = false;

    // Helvetica advance widths for ASCII 32..126 (1/1000 em).
    protected static $widths = array(
        278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278,
        556, 556, 556, 556, 556, 556, 556, 556, 556, 556, 278, 278, 584, 584, 584, 556,
        1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722, 778,
        667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556,
        333, 556, 556, 500, 556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556,
        556, 556, 333, 500, 278, 556, 500, 722, 500, 500, 500, 334, 260, 334, 584,
    );

    public function addPage()
    {
        $this->closePage();
        $this->buffer = '';
        $this->open = true;
    }

    protected function closePage()
    {
        if ($this->open) {
            $this->pages[] = $this->buffer;
            $this->open = false;
        }
    }

    public function pageNumber()
    {
        return count($this->pages) + ($this->open ? 1 : 0);
    }

    protected static function rgb($hex)
    {
        $c = color_rgb($hex);
        return sprintf('%.3F %.3F %.3F', $c[0] / 255, $c[1] / 255, $c[2] / 255);
    }

    /** Convert UTF-8 to the single-byte encoding the built-in fonts use. */
    protected static function encode($text)
    {
        $text = strtr((string) $text, array(
            "\xE2\x80\x99" => "'", "\xE2\x80\x98" => "'", "\xE2\x80\x9C" => '"', "\xE2\x80\x9D" => '"',
            "\xE2\x80\x93" => '-', "\xE2\x80\x94" => '-', "\xE2\x80\xA6" => '...', "\xC2\xA0" => ' ',
        ));
        if (function_exists('iconv')) {
            $converted = @iconv('UTF-8', 'Windows-1252//TRANSLIT//IGNORE', $text);
            if ($converted !== false) {
                return $converted;
            }
        }
        return preg_replace('/[^\x20-\x7E]/', '?', $text);
    }

    protected static function escape($text)
    {
        return strtr($text, array('\\' => '\\\\', '(' => '\\(', ')' => '\\)', "\r" => '', "\n" => ' '));
    }

    public function textWidth($text, $size, $bold = false)
    {
        $text = self::encode($text);
        $total = 0;
        for ($i = 0, $n = strlen($text); $i < $n; $i++) {
            $code = ord($text[$i]);
            $total += ($code >= 32 && $code <= 126) ? self::$widths[$code - 32] : 556;
        }
        return $total * $size / 1000 * ($bold ? 1.060 : 1);
    }

    public function wrap($text, $size, $maxWidth, $bold = false)
    {
        $lines = array();
        $line = '';
        foreach (preg_split('/\s+/', trim((string) $text)) as $word) {
            $candidate = $line === '' ? $word : $line . ' ' . $word;
            if ($line !== '' && $this->textWidth($candidate, $size, $bold) > $maxWidth) {
                $lines[] = $line;
                $line = $word;
            } else {
                $line = $candidate;
            }
        }
        if ($line !== '') {
            $lines[] = $line;
        }
        return $lines;
    }

    public function text($x, $y, $text, $size = 10, $bold = false, $hex = '#000000')
    {
        $this->buffer .= sprintf(
            "BT /%s %.2F Tf %s rg %.2F %.2F Td (%s) Tj ET\n",
            $bold ? 'F2' : 'F1', $size, self::rgb($hex), $x, self::HEIGHT - $y, self::escape(self::encode($text))
        );
    }

    public function rect($x, $y, $w, $h, $hex)
    {
        $this->buffer .= sprintf("%s rg %.2F %.2F %.2F %.2F re f\n", self::rgb($hex), $x, self::HEIGHT - $y - $h, $w, $h);
    }

    public function line($x1, $y1, $x2, $y2, $hex = '#cccccc', $width = 0.750)
    {
        $this->buffer .= sprintf(
            "%s RG %.2F w %.2F %.2F m %.2F %.2F l S\n",
            self::rgb($hex), $width, $x1, self::HEIGHT - $y1, $x2, self::HEIGHT - $y2
        );
    }

    public function output()
    {
        $this->closePage();

        $objects = array();
        $objects[1] = '<< /Type /Catalog /Pages 2 0 R >>';
        $objects[3] = '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>';
        $objects[4] = '<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>';

        $kids = array();
        $n = 5;
        foreach ($this->pages as $content) {
            $kids[] = $n . ' 0 R';
            $objects[$n] = '<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ' . self::WIDTH . ' ' . self::HEIGHT . '] '
                . '/Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ' . ($n + 1) . ' 0 R >>';
            $objects[$n + 1] = '<< /Length ' . strlen($content) . " >>\nstream\n" . $content . 'endstream';
            $n += 2;
        }
        $objects[2] = '<< /Type /Pages /Kids [' . implode(' ', $kids) . '] /Count ' . count($kids) . ' >>';
        $info = $n;
        $objects[$info] = '<< /Title (' . self::escape(self::encode($this->title)) . ') /Author (' . self::escape(self::encode($this->author))
            . ') /Creator (Website document service) /CreationDate (D:' . date('YmdHis') . ') >>';
        ksort($objects);

        $pdf = "%PDF-1.4\n%\xE2\xE3\xCF\xD3\n";
        $offsets = array();
        foreach ($objects as $id => $body) {
            $offsets[$id] = strlen($pdf);
            $pdf .= $id . " 0 obj\n" . $body . "\nendobj\n";
        }
        $xref = strlen($pdf);
        $count = count($objects) + 1;
        $pdf .= "xref\n0 " . $count . "\n0000000000 65535 f \n";
        for ($i = 1; $i < $count; $i++) {
            $pdf .= sprintf("%010d 00000 n \n", $offsets[$i]);
        }
        $pdf .= "trailer\n<< /Size " . $count . ' /Root 1 0 R /Info ' . $info . " 0 R >>\nstartxref\n" . $xref . "\n%%EOF\n";
        return $pdf;
    }
}
