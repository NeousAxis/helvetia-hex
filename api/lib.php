<?php
// Helvetia Hex: fonctions communes du registre public des actions.
declare(strict_types=1);

// Les erreurs vont au journal du serveur, jamais dans la page.
ini_set('display_errors', '0');
ini_set('log_errors', '1');

function cfg(): array
{
    static $c = null;
    if ($c === null) {
        $c = require __DIR__ . '/config.php';
    }
    return $c;
}

function data_dir(): string
{
    return __DIR__ . '/data';
}

function json_out($value, int $code = 200, string $cache = 'no-store'): void
{
    http_response_code($code);
    header('Content-Type: application/json; charset=utf-8');
    header('X-Content-Type-Options: nosniff');
    header('Cache-Control: ' . $cache);
    echo json_encode($value, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES);
    exit;
}

function fail(string $message, int $code = 400): void
{
    json_out(['ok' => false, 'error' => $message], $code);
}

function empty_store(): array
{
    return ['actions' => [], 'rate' => [], 'mail' => [], 'domains' => []];
}

// Domaines des administrations reconnus d'office: la Confédération pour toutes les communes,
// chaque canton pour ses communes. Les domaines communaux sont reconnus par la modération (store['domains']).
const FEDERAL_DOMAINS = ['admin.ch'];
const CANTON_DOMAINS = [
    'zh.ch' => 'ZH', 'be.ch' => 'BE', 'lu.ch' => 'LU', 'ur.ch' => 'UR', 'sz.ch' => 'SZ', 'ow.ch' => 'OW', 'nw.ch' => 'NW',
    'gl.ch' => 'GL', 'zg.ch' => 'ZG', 'fr.ch' => 'FR', 'so.ch' => 'SO', 'bs.ch' => 'BS', 'bl.ch' => 'BL', 'sh.ch' => 'SH',
    'ar.ch' => 'AR', 'ai.ch' => 'AI', 'sg.ch' => 'SG', 'gr.ch' => 'GR', 'ag.ch' => 'AG', 'tg.ch' => 'TG', 'ti.ch' => 'TI',
    'vd.ch' => 'VD', 'vs.ch' => 'VS', 'ne.ch' => 'NE', 'ge.ch' => 'GE', 'jura.ch' => 'JU',
];

function email_domain(string $email): string
{
    $at = strrpos($email, '@');
    return $at === false ? '' : mb_strtolower(substr($email, $at + 1), 'UTF-8');
}

function domain_matches(string $d, string $base): bool
{
    return $d === $base || (strlen($d) > strlen($base) && substr($d, -strlen($base) - 1) === '.' . $base);
}

// Référence produite au déploiement: canton de chaque commune et valeurs fédérales par année.
function ref(): array
{
    static $r = null;
    if ($r === null) {
        $r = json_decode((string) @file_get_contents(data_dir() . '/ref.json'), true) ?: ['kt' => [], 'fed' => []];
    }
    return $r;
}

// À quel titre l'adresse est reconnue pour cette commune, ou null.
function trusted_as(array $store, string $domain, int $bfs): ?string
{
    if ($domain === '') {
        return null;
    }
    foreach (FEDERAL_DOMAINS as $b) {
        if (domain_matches($domain, $b)) {
            return 'Confédération';
        }
    }
    $kt = ref()['kt'][(string) $bfs] ?? '';
    foreach (CANTON_DOMAINS as $b => $k) {
        if ($k === $kt && domain_matches($domain, $b)) {
            return 'canton';
        }
    }
    foreach (($store['domains'] ?? []) as $b => $list) {
        if (is_array($list) && in_array($bfs, $list, true) && domain_matches($domain, (string) $b)) {
            return 'commune';
        }
    }
    return null;
}

// Lecture et écriture sous verrou exclusif: lit le fichier, applique $fn, réécrit atomiquement.
function with_store(callable $fn)
{
    $dir = data_dir();
    if (!is_dir($dir)) {
        mkdir($dir, 0750, true);
    }
    $lock = fopen($dir . '/store.lock', 'c');
    flock($lock, LOCK_EX);
    try {
        $file = $dir . '/actions.json';
        $store = is_file($file) ? json_decode((string) file_get_contents($file), true) : null;
        $store = is_array($store) ? $store + empty_store() : empty_store();
        $result = $fn($store);
        $tmp = $file . '.' . bin2hex(random_bytes(4)) . '.tmp';
        file_put_contents($tmp, json_encode($store, JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES));
        rename($tmp, $file);
        return $result;
    } finally {
        flock($lock, LOCK_UN);
        fclose($lock);
    }
}

function read_store(): array
{
    $file = data_dir() . '/actions.json';
    if (!is_file($file)) {
        return empty_store();
    }
    $fh = fopen($file, 'r');
    flock($fh, LOCK_SH);
    $raw = stream_get_contents($fh);
    flock($fh, LOCK_UN);
    fclose($fh);
    $store = json_decode((string) $raw, true);
    return is_array($store) ? $store + empty_store() : empty_store();
}

function hsh(string $s): string
{
    return hash('sha256', cfg()['pepper'] . '|' . $s);
}

function new_token(): string
{
    return bin2hex(random_bytes(24));
}

function esc(string $s): string
{
    return htmlspecialchars($s, ENT_QUOTES | ENT_SUBSTITUTE, 'UTF-8');
}

function communes(): array
{
    static $m = null;
    if ($m === null) {
        $m = json_decode((string) file_get_contents(data_dir() . '/communes.json'), true) ?: [];
    }
    return $m;
}

// Texte d'une ligne: caractères de contrôle retirés, espaces resserrés, longueur bornée.
function clean_text($v, int $min, int $max): ?string
{
    if (!is_string($v)) {
        return $min === 0 ? '' : null;
    }
    $v = preg_replace('/[\x00-\x1F\x7F]+/u', ' ', $v);
    if ($v === null) {
        return null;
    }
    $v = trim(preg_replace('/\s+/u', ' ', $v) ?? '');
    $n = mb_strlen($v, 'UTF-8');
    return ($n < $min || $n > $max) ? null : $v;
}

function find_action(array &$store, string $id): ?int
{
    foreach ($store['actions'] as $i => $a) {
        if (($a['id'] ?? '') === $id) {
            return $i;
        }
    }
    return null;
}

function send_mail(string $to, string $subject, string $text): bool
{
    $c = cfg();
    if (($c['mail_mode'] ?? 'mail') === 'log') {
        file_put_contents(data_dir() . '/mail.log', date('c') . "\nTO: $to\nSUBJECT: $subject\n$text\n\n", FILE_APPEND);
        return true;
    }
    $headers = [
        'From' => $c['mail_from'],
        'Content-Type' => 'text/plain; charset=UTF-8',
        'Content-Transfer-Encoding' => '8bit',
        'Auto-Submitted' => 'auto-generated',
    ];
    if (!function_exists('mail')) {
        error_log('helvetia-hex: la fonction mail() est désactivée sur cet hébergement');
        return false;
    }
    $subj = '=?UTF-8?B?' . base64_encode($subject) . '?=';
    try {
        return mail($to, $subj, $text, $headers, '-f' . $c['mail_envelope']);
    } catch (Throwable $e) {
        error_log('helvetia-hex: envoi impossible: ' . $e->getMessage());
        return false;
    }
}

function page(string $title, string $body, int $code = 200): void
{
    http_response_code($code);
    header('Content-Type: text/html; charset=utf-8');
    header('X-Content-Type-Options: nosniff');
    header('Cache-Control: no-store');
    header("Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'");
    $carte = esc(cfg()['site_url']);
    echo '<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        . '<meta name="robots" content="noindex"><title>' . esc($title) . ' · Helvetia Hex</title><style>'
        . 'body{margin:0;background:#0f1619;color:#ece6d6;font:15px/1.5 "Helvetica Neue",Arial,sans-serif}'
        . 'main{max-width:560px;margin:0 auto;padding:48px max(16px,env(safe-area-inset-left,0px))}'
        . 'h1{font-size:26px;line-height:1.15;margin:0 0 12px;text-transform:uppercase;letter-spacing:.02em}'
        . 'p{color:#c9d2d0}a{color:#d6a65a}.card{background:#172126;border:1px solid #33444c;border-radius:6px;padding:14px 16px;margin:16px 0}'
        . 'button{font:600 15px inherit;font-family:inherit;padding:10px 16px;border-radius:5px;border:1px solid #d6a65a;background:#1f2c32;color:#ece6d6;cursor:pointer}'
        . 'table{border-collapse:collapse;width:100%;font-size:13px}td,th{border-bottom:1px solid #33444c;padding:6px 4px;text-align:left;vertical-align:top}'
        . 'input{font:inherit;padding:8px;border-radius:4px;border:1px solid #33444c;background:#0f1619;color:#ece6d6;width:100%;box-sizing:border-box}'
        . '</style></head><body><main><h1>' . esc($title) . '</h1>' . $body
        . '<p><a href="' . $carte . '">Retour à la carte</a></p></main></body></html>';
    exit;
}
