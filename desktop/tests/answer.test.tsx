import { render, screen } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { Answer, Lines, parts } from '@/components/Answer'

const LONG = `**July** sold best with \`9155\`.

## By month
- January, 4120
- February, 3980

1. Open the file
2. Read it

\`\`\`python
print("**kept** as it is")
\`\`\`
That is all.`

describe('what a language model writes', () => {
  test('is cut into paragraphs, headings, lists and code', () => {
    expect(parts(LONG).map((part) => part.kind)).toEqual(['text', 'heading', 'list', 'list', 'code', 'text'])
  })

  test('keeps its words and loses its signs in a caption', () => {
    const { container } = render(<Lines text={'I made `Photos`.\n\n## In it\n*   **photo1.jpg**\n- photo2.jpg\n```\ncode\n```'} />)
    expect(container.textContent).toBe('I made Photos.\n\nIn it\n• photo1.jpg\n• photo2.jpg\ncode\n')
    expect(screen.getByText('Photos').tagName).toBe('CODE')
  })

  test('shows bold words, code and lists instead of the signs for them', () => {
    const { container } = render(<Answer text={LONG} />)
    expect(screen.getByText('July').tagName).toBe('STRONG')
    expect(screen.getByText('9155').tagName).toBe('CODE')
    expect(container.querySelectorAll('ul > li')).toHaveLength(2)
    expect(container.querySelectorAll('ol > li')).toHaveLength(2)
    expect(container.querySelector('pre')?.textContent).toBe('print("**kept** as it is")')
    expect(container.textContent).not.toContain('## ')
  })

  test.each(['2 ** 3 is 8 and 3 ** 2 is 9', 'my_file_name.py and a*b*c', 'it costs 5 * 3', 'not **closed', '<b>not a tag</b> <script>alert(1)</script>'])('leaves %s as it was written', (text) => {
    const { container } = render(<Answer text={text} />)
    expect(container.textContent).toBe(text)
    expect(container.querySelector('strong, b, script')).toBeNull()
  })

  test('shows code whose end is still on its way', () => {
    const { container } = render(<Answer text={'Here it is:\n```\nfirst line\nsecond'}><i data-testid="cursor" /></Answer>)
    expect(container.querySelector('pre')?.textContent).toBe('first line\nsecond')
    expect(container.querySelector('pre')?.contains(screen.getByTestId('cursor'))).toBe(true)
  })
})
