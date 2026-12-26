import { xchacha20poly1305 } from '@noble/ciphers/chacha.js';
import { bytesToHex, bytesToUtf8, hexToBytes, utf8ToBytes } from '@noble/ciphers/utils.js';
import * as Crypto from 'expo-crypto';
import * as SecureStore from 'expo-secure-store';

// Encrypts what the app keeps on this phone. The key lives in the platform
// secure store and never leaves the device.
const NAME='cache_key', MARK='v1:';
let key:Promise<Uint8Array>|undefined;
function cacheKey() {
  if(!key) key=(async()=>{
    const saved=await SecureStore.getItemAsync(NAME);
    if(saved) return hexToBytes(saved);
    const fresh=Crypto.getRandomBytes(32);
    await SecureStore.setItemAsync(NAME,bytesToHex(fresh),
      {keychainAccessible:SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY});
    return fresh;
  })().catch(error=>{key=undefined;throw error;});  // Try again next time.
  return key;
}
export const sealed=(text:string)=>text.startsWith(MARK);
export async function seal(text:string) {
  const nonce=Crypto.getRandomBytes(24);
  return MARK+bytesToHex(nonce)+bytesToHex(xchacha20poly1305(await cacheKey(),nonce).encrypt(utf8ToBytes(text)));
}
// Returns undefined for text written with a key this phone no longer has.
export async function unseal(text:string) {
  if(!sealed(text)) return undefined;
  const secret=await cacheKey();
  try {
    const bytes=hexToBytes(text.slice(MARK.length));
    return bytesToUtf8(xchacha20poly1305(secret,bytes.subarray(0,24)).decrypt(bytes.subarray(24)));
  } catch {return undefined;}
}
// Forgets a key that can no longer be read, so signing in again can start over.
export async function repairKey() {
  try {await cacheKey();} catch {await SecureStore.deleteItemAsync(NAME).catch(()=>{});}
}
