<?php
declare(strict_types=1);

if (basename((string)($_SERVER['SCRIPT_FILENAME'] ?? '')) === basename(__FILE__)) {
    http_response_code(403);
    exit('Forbidden');
}

/**
 * Loads environment variables from parent ../.env or local .env (for Hostinger deployment).
 */
function loadOntologyEnv(): array
{
    $candidates = [
        dirname(__DIR__, 2) . '/.env',
        dirname(__DIR__) . '/.env',
    ];
    $env = [];
    foreach ($candidates as $path) {
        if (is_file($path) && is_readable($path)) {
            $lines = file($path, FILE_IGNORE_NEW_LINES | FILE_SKIP_EMPTY_LINES) ?: [];
            foreach ($lines as $rawLine) {
                $line = trim($rawLine);
                if ($line === '' || str_starts_with($line, '#') || !str_contains($line, '=')) {
                    continue;
                }
                [$k, $v] = explode('=', $line, 2);
                $v = trim($v);
                if (
                    (str_starts_with($v, "'") && str_ends_with($v, "'")) ||
                    (str_starts_with($v, '"') && str_ends_with($v, '"'))
                ) {
                    $v = substr($v, 1, -1);
                }
                $env[trim($k)] = $v;
            }
            break;
        }
    }

    $allowedEnvKeys = [
        'DB_HOST',
        'DB_PORT',
        'DB_NAME',
        'DB_USER',
        'DB_PASSWORD',
        'DEEPSEEK_API_KEY',
        'DEEPSEEK_MODEL',
        'APP_LOGIN_ID',
        'APP_PASSWORD',
        'APP_PASSWORD_HASH',
    ];
    foreach ($allowedEnvKeys as $key) {
        $sysVal = getenv($key);
        if ($sysVal !== false && $sysVal !== '' && !isset($env[$key])) {
            $env[$key] = $sysVal;
        }
    }
    return $env;
}

/**
 * Starts a hardened PHP session with HttpOnly, SameSite=Strict, and Secure (over HTTPS).
 */
function startOntologySession(): void
{
    if (session_status() === PHP_SESSION_ACTIVE) {
        return;
    }
    $isHttps = (!empty($_SERVER['HTTPS']) && $_SERVER['HTTPS'] !== 'off')
        || (strtolower((string)($_SERVER['HTTP_X_FORWARDED_PROTO'] ?? '')) === 'https')
        || ((int)($_SERVER['SERVER_PORT'] ?? 80) === 443);

    ini_set('session.use_strict_mode', '1');
    ini_set('session.use_only_cookies', '1');
    session_name('ONTOLOGY_SESSID');
    session_set_cookie_params([
        'lifetime' => 28800, // 8 hours
        'path'     => '/',
        'domain'   => '',
        'secure'   => $isHttps,
        'httponly' => true,
        'samesite' => 'Strict',
    ]);
    session_start();
}

/**
 * Safely resolves client IP behind reverse proxies without trusting spoofed headers on public IPs.
 */
function getClientIpAddress(): string
{
    $remote = trim((string)($_SERVER['REMOTE_ADDR'] ?? '0.0.0.0'));
    $isPublicRemote = filter_var(
        $remote,
        FILTER_VALIDATE_IP,
        FILTER_FLAG_NO_PRIV_RANGE | FILTER_FLAG_NO_RES_RANGE
    ) !== false;

    if (!$isPublicRemote && !empty($_SERVER['HTTP_X_FORWARDED_FOR'])) {
        $parts = explode(',', (string)$_SERVER['HTTP_X_FORWARDED_FOR']);
        $candidate = trim($parts[0]);
        if (filter_var($candidate, FILTER_VALIDATE_IP) !== false) {
            return $candidate;
        }
    }
    return filter_var($remote, FILTER_VALIDATE_IP) !== false ? $remote : '0.0.0.0';
}

/**
 * Atomic file-backed sliding-window IP rate limiter stored in OS temp dir (outside web root).
 */
function enforceIpRateLimit(string $bucket, string $ip, int $maxRequests, int $windowSeconds): void
{
    $file = rtrim(sys_get_temp_dir(), DIRECTORY_SEPARATOR)
        . DIRECTORY_SEPARATOR
        . 'ont_rl_' . hash('sha256', $bucket . '|' . $ip) . '.json';

    $now = time();
    $fp = @fopen($file, 'c+');
    if ($fp === false) {
        return;
    }

    try {
        if (!flock($fp, LOCK_EX)) {
            return;
        }
        $raw = stream_get_contents($fp);
        $timestamps = [];
        if (is_string($raw) && $raw !== '') {
            $decoded = json_decode($raw, true);
            if (is_array($decoded)) {
                foreach ($decoded as $ts) {
                    $tsInt = (int)$ts;
                    if ($tsInt > ($now - $windowSeconds)) {
                        $timestamps[] = $tsInt;
                    }
                }
            }
        }

        if (count($timestamps) >= $maxRequests) {
            $oldest = $timestamps[0];
            $retryAfter = max(1, ($oldest + $windowSeconds) - $now);
            header("Retry-After: {$retryAfter}");
            http_response_code(429);
            echo json_encode([
                'ok'    => false,
                'error' => "Rate limit exceeded. Please wait {$retryAfter}s before trying again.",
            ], JSON_UNESCAPED_SLASHES);
            exit;
        }

        $timestamps[] = $now;
        ftruncate($fp, 0);
        rewind($fp);
        fwrite($fp, json_encode($timestamps));
        fflush($fp);
    } finally {
        @flock($fp, LOCK_UN);
        @fclose($fp);
    }
}

function createPdoConnection(array $env): PDO
{
    $configuredHost = $env['DB_HOST'] ?? 'srv1674.hstgr.io';
    $port = (int)($env['DB_PORT'] ?? 3306);
    $db   = $env['DB_NAME'] ?? 'u409673832_ontology';
    $user = $env['DB_USER'] ?? '';
    $pass = $env['DB_PASSWORD'] ?? '';

    // When hosted directly on Hostinger (Linux), localhost socket is <1ms and bypasses external hairpin NAT;
    // locally on macOS/dev, it falls back seamlessly to srv1674.hstgr.io.
    $hostsToTry = PHP_OS_FAMILY === 'Linux'
        ? array_values(array_unique(['localhost', '127.0.0.1', $configuredHost]))
        : [$configuredHost];

    $lastException = null;
    foreach ($hostsToTry as $host) {
        try {
            $dsn = sprintf('mysql:host=%s;port=%d;dbname=%s;charset=utf8mb4', $host, $port, $db);
            $multiStmtAttr = class_exists('Pdo\\Mysql')
                ? \Pdo\Mysql::ATTR_MULTI_STATEMENTS
                : PDO::MYSQL_ATTR_MULTI_STATEMENTS;
            $pdo = new PDO($dsn, $user, $pass, [
                PDO::ATTR_ERRMODE            => PDO::ERRMODE_EXCEPTION,
                PDO::ATTR_DEFAULT_FETCH_MODE => PDO::FETCH_ASSOC,
                PDO::ATTR_EMULATE_PREPARES   => false,
                PDO::ATTR_TIMEOUT            => 10,
                $multiStmtAttr               => false,
            ]);
            // Guardrail 1 & 4: Cap per-statement runtime (5s) and lock session READ ONLY by default
            $pdo->exec('SET SESSION max_statement_time = 5');
            $pdo->exec('SET SESSION TRANSACTION READ ONLY');
            return $pdo;
        } catch (PDOException $e) {
            $lastException = $e;
        }
    }
    throw $lastException ?? new RuntimeException('Database connection failed.');
}
