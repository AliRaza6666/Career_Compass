import { Link } from 'react-router'
import { BrandMark } from '@/components/BrandMark'
import { FOOTER_LINKS, sectionHref } from '@/lib/routes'

const CURRENT_YEAR = new Date().getFullYear()

/** Footer for public pages. Carries id="about", the target of the navbar's "About" link (spec §4.6). */
export function PublicFooter() {
  return (
    <footer
      id="about"
      tabIndex={-1}
      className="flex flex-col items-center gap-[18px] border-t border-line px-[7%] py-[22px] text-center text-xs text-muted-foreground outline-none tablet:px-[6.5%] tablet:py-[25px] desktop:flex-row desktop:justify-between desktop:text-left"
    >
      <div>
        <Link
          to={sectionHref('home')}
          aria-label="Career Compass home"
          className="inline-block rounded-xl outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
        >
          <BrandMark size="sm" />
        </Link>
        <p className="mt-2">Career Compass — An AI-powered career guidance and roadmap platform 03f.</p>
      </div>

      <p>© {CURRENT_YEAR} Career Compass. All rights reserved.</p>

      <nav aria-label="Footer">
        <ul className="flex gap-5">
          {FOOTER_LINKS.map((link) => (
            <li key={link.section}>
              <Link
                to={sectionHref(link.section)}
                className="rounded whitespace-nowrap outline-none hover:text-purple-dark focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
      </nav>
    </footer>
  )
}
