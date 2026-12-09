export interface CardDetailRow {
  label: string;
  value: string;
}

const normalizeLabel = (label: string): string => label.trim().replace(/\s+/g, ' ').toLocaleLowerCase();

/** Retain each card's existing detail labels and only accept API values with matching labels. */
export const mapCardDetailRows = (
  cardRows: readonly CardDetailRow[] | undefined,
  liveDetails: readonly CardDetailRow[] | undefined,
  unavailableValue = 'N/A',
): CardDetailRow[] | undefined => {
  if (!cardRows) return undefined;

  const liveDetailsByLabel = new Map(
    (liveDetails ?? []).map((detail) => [normalizeLabel(detail.label), detail.value]),
  );

  return cardRows.map((row) => ({
    ...row,
    value: liveDetailsByLabel.get(normalizeLabel(row.label)) ?? unavailableValue,
  }));
};
