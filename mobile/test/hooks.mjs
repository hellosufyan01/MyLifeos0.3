const stubs = {
  'expo-sqlite': new URL('./expo-sqlite.mjs', import.meta.url).href,
  'expo-secure-store': new URL('./expo-secure-store.mjs', import.meta.url).href,
  'expo-crypto': new URL('./expo-crypto.mjs', import.meta.url).href,
  'expo-notifications': new URL('./expo-notifications.mjs', import.meta.url).href,
  'react-native': new URL('./react-native.mjs', import.meta.url).href,
};
export async function resolve(specifier, context, next) {
  if (stubs[specifier]) return { url: stubs[specifier], shortCircuit: true };
  if (specifier.startsWith('./') && context.parentURL?.endsWith('.ts') && !specifier.endsWith('.ts'))
    return next(specifier + '.ts', context);
  return next(specifier, context);
}
