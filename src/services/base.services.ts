import { prisma } from '@/lib/prisma';

export abstract class BaseService {
	protected prisma = prisma;
}
