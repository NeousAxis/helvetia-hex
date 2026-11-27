<?php
// Helvetia Hex: liste publique des actions (GET) et déclaration d'une action (POST, confirmée par e-mail).
declare(strict_types=1);
require __DIR__ . '/lib.php';

const TYPES = ['solaire', 'chauffage', 'renovation', 'vehicules', 'trafic', 'plan', 'autre'];
const PORTEURS = ['Commune', 'Canton', 'Confédération', 'Association', 'Entreprise', 'Autre'];
const PUBLIC_FIELDS = ['id', 'bfs', 'date', 'type', 'title', 'admin', 'org', 'src', 'note', 'published_at', 'kind', 'ind', 'year', 'value'];
// Données chiffrées qu'une administration peut déclarer pour sa commune: libellé fixe et bornes de la valeur.
const DATA_IND = [
    'heat' => ['Part des bâtiments chauffés aux énergies renouvelables (%)', 0, 100],
    'fos' => ['Part des bâtiments chauffés au gaz ou au mazout (%)', 0, 100],
    'ecar' => ['Part des voitures électriques dans le parc (%)', 0, 100],
    'pvkw' => ['Puissance solaire installée (kW)', 0, 5000000],
];

$c = cfg();
$method = $_SERVER['REQUEST_METHOD'] ?? 'GET';

if ($method === 'GET') {
    $out = [];
    foreach (read_store()['actions'] as $a) {
        if (($a['status'] ?? '') === 'published') {
            $out[] = array_intersect_key($a, array_flip(PUBLIC_FIELDS));
        }
    }
    json_out($out, 200, 'public, max-age=30');
}
if ($method !== 'POST') {
    fail('Méthode non prise en charge.', 405);
}

// Requête du même site uniquement
$origin = $_SERVER['HTTP_ORIGIN'] ?? '';
if (!in_array($origin, $c['allowed_origins'], true)) {
    fail("Cette déclaration doit être envoyée depuis la carte.", 403);
}
$in = json_decode((string) file_get_contents('php://input', false, null, 0, 16384), true);
if (!is_array($in)) {
    fail('Données illisibles.');
}
if (!empty($in['website'])) {
    json_out(['ok' => true, 'pending' => true]);   // champ piège rempli: on ne fait rien
}

$names = communes();
$bfs = is_numeric($in['bfs'] ?? null) ? (int) $in['bfs'] : 0;
if (!isset($names[(string) $bfs])) {
    fail('Commune inconnue.');
}
$kind = ($in['kind'] ?? 'action') === 'data' ? 'data' : 'action';
$extra = [];
if ($kind === 'data') {
    // une valeur chiffrée pour une année passée; intitulé et type fixés ici, jamais repris du texte saisi
    $ind = is_string($in['ind'] ?? null) && isset(DATA_IND[$in['ind']]) ? $in['ind'] : null;
    $year = is_int($in['year'] ?? null) ? $in['year'] : (is_string($in['year'] ?? null) && ctype_digit($in['year']) ? (int) $in['year'] : 0);
    $value = is_int($in['value'] ?? null) || is_float($in['value'] ?? null) ? (float) $in['value'] : (is_string($in['value'] ?? null) && is_numeric($in['value']) ? (float) $in['value'] : NAN);
    if ($ind === null) {
        fail('Indicateur inconnu.');
    }
    if ($year < 1990 || $year > (int) date('Y')) {
        fail('Année invalide.');
    }
    if (!is_finite($value) || $value < DATA_IND[$ind][1] || $value > DATA_IND[$ind][2]) {
        fail('Valeur hors des bornes pour cet indicateur.');
    }
    $in['date'] = sprintf('%04d-12-31', $year);
    $in['type'] = 'autre';
    $in['title'] = DATA_IND[$ind][0] . ', ' . $year;
    $extra = ['kind' => 'data', 'ind' => $ind, 'year' => $year, 'value' => round($value, 3)];
}
$date = is_string($in['date'] ?? null) ? $in['date'] : '';
if (!preg_match('/^(\d{4})-(\d{2})-(\d{2})$/', $date, $d) || !checkdate((int) $d[2], (int) $d[3], (int) $d[1])
    || $date < '1990-01-01' || $date > date('Y-m-d', strtotime('+5 years'))) {
    fail('Date invalide.');
}
$type = in_array($in['type'] ?? '', TYPES, true) ? $in['type'] : null;
$admin = in_array($in['admin'] ?? '', PORTEURS, true) ? $in['admin'] : null;
$title = clean_text($in['title'] ?? null, 3, 140);
$org = clean_text($in['org'] ?? null, 2, 120);
$note = clean_text($in['note'] ?? '', 0, 600);
$src = is_string($in['src'] ?? null) ? trim($in['src']) : '';
$email = is_string($in['email'] ?? null) ? trim($in['email']) : '';
if (!$type || !$admin) {
    fail('Type ou porteur invalide.');
}
if ($title === null) {
    fail("L'intitulé doit compter entre 3 et 140 caractères.");
}
if ($org === null) {
    fail("Indiquez le nom de l'organisation.");
}
if ($note === null) {
    fail('La note ne doit pas dépasser 600 caractères.');
}
if (strlen($src) > 500 || !preg_match('#^https://[^\s<>"]+$#', $src) || !filter_var($src, FILTER_VALIDATE_URL)) {
    fail('Une source publique (lien https://) est nécessaire.');
}
if (strlen($email) > 200 || !filter_var($email, FILTER_VALIDATE_EMAIL)) {
    fail('Adresse e-mail invalide.');
}

// Contrôle de vraisemblance d'une donnée chiffrée: écart avec la statistique fédérale de la même année,
// ou saut par rapport aux valeurs déjà publiées pour la même commune. Un écart envoie la déclaration en validation.
function plausibility(array $store, int $bfs, array $x): array
{
    $why = [];
    $fed = ref()['fed'][(string) $bfs][$x['ind']] ?? [];
    $f = $fed[(string) $x['year']] ?? null;
    if ($f !== null) {
        if ($x['ind'] === 'pvkw') {
            if ($f > 50 && ($x['value'] < 0.5 * $f || $x['value'] > 2 * $f)) {
                $why[] = sprintf('écart avec la statistique fédérale %d : %s kW déclarés, %s kW publiés', $x['year'], number_format($x['value'], 0, ',', "\u{202F}"), number_format((float) $f, 0, ',', "\u{202F}"));
            }
        } elseif (abs($x['value'] - (float) $f) > 20) {
            $why[] = sprintf('écart avec la statistique fédérale %d : %s %% déclarés, %s %% publiés', $x['year'], str_replace('.', ',', (string) $x['value']), str_replace('.', ',', (string) $f));
        }
    }
    foreach ($store['actions'] as $a) {
        if (($a['kind'] ?? '') !== 'data' || ($a['status'] ?? '') !== 'published' || (int) $a['bfs'] !== $bfs || $a['ind'] !== $x['ind'] || (int) $a['year'] === $x['year']) {
            continue;
        }
        $dy = abs($x['year'] - (int) $a['year']);
        $jump = $x['ind'] === 'pvkw'
            ? ((float) $a['value'] > 0 ? abs($x['value'] / (float) $a['value'] - 1) / $dy : 0)
            : abs($x['value'] - (float) $a['value']) / $dy;
        if (($x['ind'] === 'pvkw' && $jump > 1) || ($x['ind'] !== 'pvkw' && $jump > 15)) {
            $why[] = sprintf('saut important par rapport à la valeur publiée pour %d', (int) $a['year']);
            break;
        }
    }
    return $why;
}

$now = time();
$domain = email_domain($email);
$ipH = hsh('ip:' . ($_SERVER['REMOTE_ADDR'] ?? '0'));
$emH = hsh('em:' . mb_strtolower($email, 'UTF-8'));
$id = bin2hex(random_bytes(8));
$ct = new_token();
$rt = new_token();

$res = with_store(function (array &$store) use ($now, $ipH, $emH, $id, $ct, $rt, $bfs, $date, $type, $admin, $title, $org, $note, $src, $c, $extra, $domain) {
    // ménage: limites de débit sur 24 h, déclarations non confirmées après 7 jours
    $store['rate'] = array_values(array_filter($store['rate'], fn($r) => $r['t'] > $now - 86400));
    $store['actions'] = array_values(array_filter($store['actions'], fn($a) => !(($a['status'] ?? '') === 'pending' && $a['created_at'] < $now - 7 * 86400)));
    $today = date('Y-m-d', $now);
    $store['mail'] = array_filter($store['mail'], fn($n, $day) => $day === $today, ARRAY_FILTER_USE_BOTH);
    $ipHour = $ipDay = $emDay = 0;
    foreach ($store['rate'] as $r) {
        if ($r['ip'] === $ipH) {
            $ipDay++;
            if ($r['t'] > $now - 3600) {
                $ipHour++;
            }
        }
        if ($r['em'] === $emH) {
            $emDay++;
        }
    }
    if ($ipHour >= 5 || $ipDay >= 20) {
        return [429, "Trop d'envois depuis cette connexion. Réessayez plus tard."];
    }
    if ($emDay >= 5) {
        return [429, "Cette adresse a déjà reçu plusieurs confirmations aujourd'hui. Réessayez demain."];
    }
    if (($store['mail'][$today] ?? 0) >= (int) $c['daily_mail_cap']) {
        return [503, "Le service d'envoi est saturé pour aujourd'hui. Réessayez demain."];
    }
    // publication directe seulement pour une adresse d'administration reconnue et une valeur vraisemblable
    $trust = trusted_as($store, $domain, $bfs);
    $review = $trust === null ? ['adresse e-mail hors des administrations reconnues pour cette commune (' . $domain . ')'] : [];
    if ($extra) {
        $review = array_merge($review, plausibility($store, $bfs, $extra));
    }
    $store['rate'][] = ['t' => $now, 'ip' => $ipH, 'em' => $emH];
    $store['mail'][$today] = ($store['mail'][$today] ?? 0) + 1;
    $store['actions'][] = [
        'id' => $id, 'status' => 'pending', 'created_at' => $now,
        'bfs' => $bfs, 'date' => $date, 'type' => $type, 'title' => $title, 'admin' => $admin, 'org' => $org, 'src' => $src, 'note' => $note,
        'email_hash' => $emH, 'confirm_hash' => hsh('c:' . $ct), 'remove_hash' => hsh('r:' . $rt),
        'domain' => $domain, 'trust' => $trust, 'review' => $review,
    ] + $extra;
    return null;
});
if ($res !== null) {
    fail($res[1], $res[0]);
}

// Message fixe: aucun texte saisi par l'expéditeur n'y figure, hormis le nom officiel de la commune.
$base = rtrim($c['site_url'], '/') . '/api/';
$text = "Bonjour,\n\n"
    . ($kind === 'data' ? "Une donnée chiffrée" : "Une action") . " concernant la commune de " . $names[(string) $bfs] . " vient d'être déclarée sur la carte Helvetia Hex avec cette adresse e-mail.\n\n"
    . "Pour la publier, ouvrez ce lien puis confirmez :\n" . $base . "confirm.php?id=$id&t=$ct\n\n"
    . "Pour la retirer à tout moment, ouvrez ce lien :\n" . $base . "remove.php?id=$id&t=$rt\n\n"
    . "Si vous n'êtes pas à l'origine de cette déclaration, ignorez ce message : elle sera effacée dans sept jours.\n\n"
    . "Helvetia Hex, carte de la transition en Suisse\n" . $c['site_url'] . "\n";
if (!send_mail($email, 'Confirmez votre déclaration sur Helvetia Hex', $text)) {
    with_store(function (array &$store) use ($id) {
        $i = find_action($store, $id);
        if ($i !== null) {
            array_splice($store['actions'], $i, 1);
        }
    });
    fail("L'e-mail de confirmation n'a pas pu être envoyé. Vérifiez l'adresse et réessayez.", 502);
}
json_out(['ok' => true, 'pending' => true]);
