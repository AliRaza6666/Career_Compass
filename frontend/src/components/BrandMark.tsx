import logoMark from '@/assets/logo/logo-mark.webp'
import { cn } from '@/lib/utils'

interface BrandMarkProps {
  /** md: navbar (21px word mark), sm: footer (17px). */
  size?: 'md' | 'sm'
  className?: string
}

/** Career Compass logo: compass "C" mark + word mark. Wrap it in a link where needed. */
export function BrandMark({ size = 'md', className }: BrandMarkProps) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-2.5 font-[850] tracking-[-0.8px] whitespace-nowrap text-ink',
        size === 'md' ? 'text-[21px]' : 'text-[17px]',
        className,
      )}
    >
      {/* Decorative: the word mark next to it already says "Career Compass". */}
      <img src={logoMark} alt="" width={34} height={34} className="size-[34px] shrink-0" />
      Career Compass
    </span>
  )
}
