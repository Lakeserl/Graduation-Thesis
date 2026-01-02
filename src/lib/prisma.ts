import { PrismaPg } from '@prisma/adapter-pg';
import { PrismaClient } from '../../.prisma/generated';

const globalForPrisma = globalThis as unknown as {
	prisma: PrismaClient | undefined;
	adapter: PrismaPg | undefined;
};

if (!process.env.POSTGRES_URI) {
	throw new Error('POSTGRES_URI is not defined in environment variables');
}

// Create Prisma adapter
const adapter = new PrismaPg({ connectionString: process.env.POSTGRES_URI });

// Create Prisma client with adapter
export const prisma =
	globalForPrisma.prisma ??
	new PrismaClient({ adapter, log: ['error', 'warn'] });

// Prevent multiple instances of Prisma Client in production
if (process.env.NODE_ENV !== 'production') {
	globalForPrisma.prisma = prisma;
	globalForPrisma.adapter = adapter;
}
