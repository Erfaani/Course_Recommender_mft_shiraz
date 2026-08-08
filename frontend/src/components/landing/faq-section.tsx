'use client';

import * as Accordion from '@radix-ui/react-accordion';
import { ChevronDown } from 'lucide-react';

/**
 * Frequently asked questions.
 *
 * Radix Accordion supplies correct keyboard interaction and ARIA wiring; the
 * chevron rotates via the `data-state` attribute Radix sets, so no state is
 * tracked here.
 */
const FAQS = [
  {
    question: 'آیا استفاده از این سرویس هزینه دارد؟',
    answer:
      'خیر. تکمیل پرسشنامه و دریافت پیشنهادها کاملاً رایگان است و نیازی به ثبت‌نام ندارد.',
  },
  {
    question: 'پیشنهادها بر چه اساسی انتخاب می‌شوند؟',
    answer:
      'پاسخ‌های شما با محتوای دوره‌ها مقایسه می‌شود: هدف شغلی، سطح فعلی، حوزه‌های مورد علاقه، بودجه و زمان در دسترس شما همگی در رتبه‌بندی تأثیر دارند. برای هر پیشنهاد، دلیل انتخاب را هم می‌بینید.',
  },
  {
    question: 'اطلاعات دوره‌ها چقدر به‌روز است؟',
    answer:
      'اطلاعات به‌صورت خودکار و روزانه از سایت رسمی مجتمع فنی تهران نمایندگی شیراز دریافت می‌شود. برای ثبت‌نام و قیمت نهایی، همیشه صفحه رسمی دوره را ببینید.',
  },
  {
    question: 'چرا برای برخی دوره‌ها مدت زمان نمایش داده نمی‌شود؟',
    answer:
      'اگر مدت دوره در صفحه رسمی آن اعلام نشده باشد، ما عددی حدسی نمایش نمی‌دهیم. برای این دوره‌ها می‌توانید با آموزشگاه تماس بگیرید.',
  },
  {
    question: 'اگر هیچ دوره‌ای پیشنهاد نشد چه کنم؟',
    answer:
      'یعنی هیچ دوره‌ای تطابق کافی با شرایط شما نداشته است — معمولاً به دلیل محدودیت بودجه. می‌توانید بودجه را تغییر دهید یا حوزه‌های بیشتری انتخاب کنید.',
  },
  {
    question: 'آیا می‌توانم پاسخ‌هایم را تغییر دهم؟',
    answer:
      'بله. هر زمان می‌توانید پرسشنامه را دوباره تکمیل کنید. پاسخ‌های قبلی شما ذخیره می‌شود تا مجبور نباشید از ابتدا شروع کنید.',
  },
] as const;

export function FaqSection() {
  return (
    <Accordion.Root type="single" collapsible className="space-y-3">
      {FAQS.map((faq, index) => (
        <Accordion.Item
          key={faq.question}
          value={`faq-${index}`}
          className="surface overflow-hidden"
        >
          <Accordion.Header>
            <Accordion.Trigger className="group flex w-full items-center justify-between gap-4 p-5 text-start font-semibold transition-colors hover:bg-muted/50">
              {faq.question}
              <ChevronDown
                aria-hidden
                className="size-5 shrink-0 text-muted-foreground transition-transform duration-200 group-data-[state=open]:rotate-180"
              />
            </Accordion.Trigger>
          </Accordion.Header>
          <Accordion.Content className="overflow-hidden data-[state=closed]:animate-accordion-up data-[state=open]:animate-accordion-down">
            <p className="px-5 pb-5 text-sm leading-relaxed text-muted-foreground">
              {faq.answer}
            </p>
          </Accordion.Content>
        </Accordion.Item>
      ))}
    </Accordion.Root>
  );
}
