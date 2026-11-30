export interface CalendarCell {
  day: number;
  date: string | null;
  inMonth: boolean;
  isToday: boolean;
  isSelected: boolean;
}


const CALENDAR_MAX_ROWS = 6;
const DAYS_IN_WEEK = 7;

/** カレンダーの入力値は `YYYY/MM/DD`（移植元の formatDate と同じ形式） */
export function formatDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}/${m}/${day}`;
}

/** 移植元 calendarRows。月末の行を埋め終えたら、その次の行（翌月の日付だけの行）まで出して止める */
export function buildCalendarRows(
  year: number,
  month: number,
  todayStr: string,
  selected: string | null,
): CalendarCell[][] {
  const firstDow = new Date(year, month, 1).getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const rows: CalendarCell[][] = [];
  let day = 1;
  let nextDay = 1;
  let done = false;
  for (let r = 0; r < CALENDAR_MAX_ROWS; r++) {
    const row: CalendarCell[] = [];
    for (let c = 0; c < DAYS_IN_WEEK; c++) {
      const cellNum = r * DAYS_IN_WEEK + c;
      if (cellNum < firstDow) {
        row.push({ day: 0, date: null, inMonth: false, isToday: false, isSelected: false });
      } else if (day > daysInMonth) {
        row.push({ day: nextDay++, date: null, inMonth: false, isToday: false, isSelected: false });
      } else {
        const dateStr = formatDate(new Date(year, month, day));
        row.push({
          day,
          date: dateStr,
          inMonth: true,
          isToday: dateStr === todayStr,
          isSelected: dateStr === selected,
        });
        day++;
      }
    }
    rows.push(row);
    if (done) break;
    if (day > daysInMonth) done = true;
  }
  return rows;
}

