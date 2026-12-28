<?php
/**
 * Compact JSON Web Token implementation used by the REST API.
 */
class Jwt
{
    public static function b64encode($data)
    {
        return rtrim(strtr(base64_encode($data), '+/', '-_'), '=');
    }

    public static function b64decode($data)
    {
        $pad = strlen($data) % 4;
        if ($pad) {
            $data .= str_repeat('=', 4 - $pad);
        }
        return base64_decode(strtr($data, '-_', '+/'));
    }

    public static function sign($input, $alg, $secret)
    {
        switch (strtoupper((string)$alg)) {
            case 'HS256':
                return hash_hmac('sha256', $input, $secret, true);
            case 'HS384':
                return hash_hmac('sha384', $input, $secret, true);
            case 'HS512':
                return hash_hmac('sha512', $input, $secret, true);
            case 'NONE':
                return '';
        }
        return null;
    }

    public static function encode($claims, $secret, $alg = 'HS256')
    {
        $header = self::b64encode(json_encode(array('typ' => 'JWT', 'alg' => $alg)));
        $payload = self::b64encode(json_encode($claims));
        $signature = self::sign($header . '.' . $payload, $alg, $secret);
        return $header . '.' . $payload . '.' . self::b64encode((string)$signature);
    }

    /** Returns the claims array, or false when the token is malformed, badly signed or expired. */
    public static function decode($token, $secret)
    {
        $parts = explode('.', (string)$token);
        if (count($parts) < 2) {
            return false;
        }
        $header = json_decode(self::b64decode($parts[0]), true);
        $claims = json_decode(self::b64decode($parts[1]), true);
        if (!is_array($header) || !is_array($claims) || empty($header['alg'])) {
            return false;
        }
        $expected = self::sign($parts[0] . '.' . $parts[1], $header['alg'], $secret);
        if ($expected === null) {
            return false;
        }
        $given = isset($parts[2]) ? self::b64decode($parts[2]) : '';
        if (!hash_equals($expected, (string)$given)) {
            return false;
        }
        if (isset($claims['exp']) && (int)$claims['exp'] < time()) {
            return false;
        }
        return $claims;
    }
}
