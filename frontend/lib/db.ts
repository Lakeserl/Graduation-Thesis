import { PrismaClient } from '@prisma/client';
import { PrismaPg } from '@prisma/adapter-pg';
import { Pool } from 'pg';

const globalForPrisma = globalThis as unknown as {
	prisma: PrismaClient | undefined;
	pool: Pool | undefined;
};

if (!process.env.POSTGRES_URI) {
	throw new Error('POSTGRES_URI is not defined in environment variables');
}

// Create PostgreSQL connection pool
const pool =
	globalForPrisma.pool ??
	new Pool({
		connectionString: process.env.POSTGRES_URI,
	});

// Create Prisma adapter
const adapter = new PrismaPg(pool);

// Create Prisma client with adapter
export const prisma = globalForPrisma.prisma ?? new PrismaClient({ adapter });

globalForPrisma.prisma = prisma;
globalForPrisma.pool = pool;
