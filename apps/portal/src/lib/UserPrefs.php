<?php
/**
 * Per-browser display preferences, stored in the "prefs" cookie.
 */
class UserPrefs
{
    public $per_page = 10;
    public $density = 'comfortable';
    public $date_format = 'M j, Y';
    public $landing = 'dashboard';

    public static $dateFormats = array(
        'M j, Y' => 'Dec 27, 2026',
        'm/d/Y' => '12/27/2026',
        'Y-m-d' => '2026-12-27',
        'j M Y' => '27 Dec 2026',
    );

    public static function fromCookie($raw)
    {
        if ($raw) {
            $prefs = @unserialize(base64_decode($raw));
            if ($prefs instanceof UserPrefs) {
                return $prefs;
            }
        }
        return new UserPrefs();
    }

    public function toCookie()
    {
        return base64_encode(serialize($this));
    }

    public function save()
    {
        setcookie('prefs', $this->toCookie(), time() + 86400 * 365, '/');
    }

    public function perPage()
    {
        $n = (int)$this->per_page;
        return in_array($n, array(10, 25, 50, 100), true) ? $n : 10;
    }

    public function dateFormat()
    {
        return isset(self::$dateFormats[$this->date_format]) ? $this->date_format : 'M j, Y';
    }

    public function density()
    {
        return $this->density === 'compact' ? 'compact' : 'comfortable';
    }
}
