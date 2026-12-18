/** «Designed and developed by» line, shared by the site footer and the results page. */
export function DesignCredit({ className = '' }: { className?: string }) {
  return (
    <p className={className}>
      طراحی و توسعه توسط{' '}
      <a
        href="https://www.linkedin.com/in/erfanjouybar"
        target="_blank"
        rel="noopener noreferrer"
        className="link-secondary fw-semibold"
      >
        عرفان جویبار
        <i className="bi bi-linkedin ms-1" aria-hidden />
      </a>
    </p>
  );
}
