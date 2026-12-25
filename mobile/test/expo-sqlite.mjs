import { DatabaseSync } from 'node:sqlite';
export async function openDatabaseAsync() {
  const db = new DatabaseSync(':memory:');
  return {
    execAsync: async sql => db.exec(sql),
    runAsync: async (sql, ...args) => db.prepare(sql).run(...args),
    getFirstAsync: async (sql, ...args) => db.prepare(sql).get(...args) ?? null,
    getAllAsync: async (sql, ...args) => db.prepare(sql).all(...args),
  };
}
