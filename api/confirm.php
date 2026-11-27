<?php
// Helvetia Hex: publication d'une action déclarée. Le lien de l'e-mail ouvre cette page; seul le bouton (POST) publie,
// pour que les antivirus qui visitent les liens ne publient rien.
declare(strict_types=1);
require __DIR__ . '/lib.php';

$post = ($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST';
$id = (string) ($post ? ($_POST['id'] ?? '') : ($_GET['id'] ?? ''));
$t = (string) ($post ? ($_POST['t'] ?? '') : ($_GET['t'] ?? ''));
if (!preg_match('/^[a-f0-9]{16}$/', $id) || !preg_match('/^[a-f0-9]{48}$/', $t)) {
    page('Lien invalide', '<p>Ce lien de confirmation est incomplet. Copiez-le en entier depuis l\'e-mail.</p>', 400);
}
$store = read_store();
$a = null;
foreach ($store['actions'] as $x) {
    if (($x['id'] ?? '') === $id) {
        $a = $x;
    }
}
if (!$a || !isset($a['confirm_hash']) || !hash_equals($a['confirm_hash'], hsh('c:' . $t))) {
    $msg = $a && ($a['status'] ?? '') === 'published' ? 'Cette déclaration est déjà publiée.' : 'Ce lien a expiré ou a déjà été utilisé.';
    page('Lien inactif', '<p>' . esc($msg) . '</p>', $a ? 200 : 404);
}
$name = communes()[(string) $a['bfs']] ?? '';
$summary = '<div class="card"><strong>' . esc($a['title']) . '</strong><br>' . esc($name) . ', ' . esc($a['date']) . '<br>Déclarée par ' . esc($a['org']) . '</div>';
if (!$post) {
    page('Publier la déclaration', $summary . '<form method="post"><input type="hidden" name="id" value="' . esc($id) . '"><input type="hidden" name="t" value="' . esc($t) . '"><button type="submit">Publier sur la carte</button></form>');
}
$ok = with_store(function (array &$store) use ($id, $t) {
    $i = find_action($store, $id);
    if ($i === null || !isset($store['actions'][$i]['confirm_hash']) || !hash_equals($store['actions'][$i]['confirm_hash'], hsh('c:' . $t))) {
        return false;
    }
    // adresse reconnue et valeur vraisemblable: publication; sinon, en attente de vérification par Régénère Plus
    if (!empty($store['actions'][$i]['review'])) {
        $store['actions'][$i]['status'] = 'review';
        $store['actions'][$i]['confirmed_at'] = gmdate('c');
        unset($store['actions'][$i]['confirm_hash']);
        return 'review';
    }
    $store['actions'][$i]['status'] = 'published';
    $store['actions'][$i]['published_at'] = gmdate('c');
    unset($store['actions'][$i]['confirm_hash']);
    return 'published';
});
if ($ok === 'review') {
    // avis à la modération: texte fixe, seuls le nom officiel de la commune et l'intitulé généré y figurent
    $c = cfg();
    if (!empty($c['mod_email'])) {
        $isData = ($a['kind'] ?? '') === 'data';
        send_mail((string) $c['mod_email'], 'Helvetia Hex : une déclaration attend votre validation',
            "Bonjour,\n\nUne déclaration confirmée par e-mail attend votre validation avant publication.\n\n"
            . "Commune : " . $name . "\n" . ($isData ? "Donnée : " . $a['title'] : "Action déclarée") . "\n\n"
            . "Page de modération : " . rtrim($c['site_url'], '/') . "/api/admin.php\n");
    }
    page('Déclaration confirmée', $summary . '<p>Merci. Votre déclaration est confirmée. Elle sera publiée après vérification par Régénère Plus, car l\'adresse utilisée n\'est pas encore reconnue comme celle d\'une administration de cette commune, ou la valeur s\'écarte fortement des statistiques publiques.</p><p>Gardez l\'e-mail : il contient le lien pour la retirer.</p>');
}
page($ok ? 'Déclaration publiée' : 'Lien inactif', $ok ? $summary . '<p>La déclaration apparaît maintenant sur la carte. Gardez l\'e-mail : il contient le lien pour la retirer.</p>' : '<p>Ce lien a expiré ou a déjà été utilisé.</p>');
