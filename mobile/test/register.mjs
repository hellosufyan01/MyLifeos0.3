// Lets Node run the app's TypeScript data layer with a real SQLite database.
import { register } from 'node:module';
register('./hooks.mjs', import.meta.url);
