// SPDX-License-Identifier: AGPL-3.0-only
// SPDX-FileCopyrightText: 2026 Anhui Reallysec Information Technology Ltd.
// Throwaway RSA key pair for e2e Enterprise-edition specs.
//
//   node e2e/license-key.mjs        → e2e/.auth/license_test_{private,public}.pem
//
// The gateway under test reads the public half through RST_LICENSE_PUBLIC_KEY_PATH
// (deploy/e2e/docker-compose.e2e.yml). Only a plain-Python build honours that
// variable; the shipped, Cython-compiled image ignores it and keeps the product
// key, so this pair unlocks nothing outside a test stack. e2e/.auth/ is gitignored
// and an existing pair is kept (the running gateway already trusts it).
import { generateKeyPairSync } from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const dir = path.join(path.dirname(fileURLToPath(import.meta.url)), '.auth')
const priv = path.join(dir, 'license_test_private.pem')
const pub = path.join(dir, 'license_test_public.pem')

fs.mkdirSync(dir, { recursive: true })
if (fs.existsSync(priv) && fs.existsSync(pub)) {
  console.log(`kept existing ${pub}`)
} else {
  const { privateKey, publicKey } = generateKeyPairSync('rsa', {
    modulusLength: 2048,
    publicKeyEncoding: { type: 'spki', format: 'pem' },
    privateKeyEncoding: { type: 'pkcs8', format: 'pem' },
  })
  fs.writeFileSync(priv, privateKey, { mode: 0o600 })
  fs.writeFileSync(pub, publicKey)
  console.log(`wrote ${pub}`)
}
