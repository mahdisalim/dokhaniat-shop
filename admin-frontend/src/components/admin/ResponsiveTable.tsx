import { Children, cloneElement, Fragment, isValidElement } from 'react';
import type { ComponentPropsWithoutRef, ReactElement, ReactNode } from 'react';

type Part = {
  children?: ReactNode; role?: string; scope?: string; colSpan?: number; rowSpan?: number;
  'aria-label'?: string; 'data-label'?: string;
};

function withChildren(element: ReactElement<Part>, role: string, children: ReactNode) {
  return cloneElement(element, { role }, children);
}

function flatten(nodes: ReactNode): ReactElement<Part>[] {
  return Children.toArray(nodes).flatMap((node) => {
    if (!isValidElement<Part>(node)) return [];
    return node.type === Fragment ? flatten(node.props.children) : [node];
  });
}

function textContent(node: ReactNode): string {
  return Children.toArray(node).map((child) => {
    if (typeof child === 'string' || typeof child === 'number') return String(child);
    if (!isValidElement<Part>(child) || typeof child.type !== 'string') return '';
    return child.props['aria-label'] || textContent(child.props.children);
  }).join(' ').trim();
}

function bodyRow(row: ReactElement<Part>, labels: string[]) {
  const cells = flatten(row.props.children);
  if (!cells.length || cells.some(({ props }) => (props.colSpan || 1) !== 1 || (props.rowSpan || 1) !== 1)) {
    return cloneElement(row, { role: 'row' });
  }
  return withChildren(row, 'row', cells.map((cell, index) => {
    const label = cell.props['data-label'] || labels[index];
    return withChildren(cell, cell.type === 'th' ? 'rowheader' : 'cell', <>
      {label && <span className="admin-table-cell-label" aria-hidden="true">{label}</span>}
      <div className="admin-table-cell-value">{cell.props.children}</div>
    </>);
  }));
}

/** Retain native table markup and labelled cells while reflowing data rows on small screens. */
export default function ResponsiveTable({ children, className = '', ...props }: ComponentPropsWithoutRef<'table'>) {
  const parts = flatten(children);
  const head = parts.find((part) => part.type === 'thead');
  const header = head && flatten(head.props.children).at(-1);
  const headings = header && flatten(header.props.children);
  if (!headings?.length || headings.some(({ props }) => (props.colSpan || 1) !== 1)) {
    return <table className={className} {...props}>{children}</table>;
  }
  const labels = headings.map((cell) => cell.props['aria-label'] || textContent(cell.props.children));
  return <table className={`${className} admin-responsive-table`} role="table" {...props}>
    {parts.map((part) => {
      if (part.type === 'thead') {
        return withChildren(part, 'rowgroup', flatten(part.props.children).map((row) =>
          withChildren(row, 'row', flatten(row.props.children).map((cell) => cloneElement(cell, { role: 'columnheader' })))));
      }
      if (part.type === 'tbody' || part.type === 'tfoot') {
        return withChildren(part, 'rowgroup', flatten(part.props.children).map((row) => bodyRow(row, labels)));
      }
      return part;
    })}
  </table>;
}
