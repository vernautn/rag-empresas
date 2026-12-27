const PATHS = {
  plus: "M12 5v14M5 12h14",
  send: "M12 19V5M6 11l6-6 6 6",
  sidebar: "M4 5h16v14H4zM9.5 5v14",
  chat: "M5 5h14v11H11l-4 3.5V16H5z",
  folder: "M3.500 6.500h6l2 2.500h9v10h-17z",
  lock: "M6 11h12v9H6zM8.500 11V8a3.500 3.500 0 0 1 7 0v3",
  usage: "M4.500 17.500a8.500 8.500 0 1 1 15 0M12 13.500l3.500-4.500",
  activity: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4.500l3 2",
  file: "M7 3.5h7l4 4v13H7zM14 3.5v4h4",
  people:
    "M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3.5 19c.4-3 2.6-4.5 5.500-4.500S14.100 16 14.500 19M15.500 5.300a3 3 0 0 1 0 5.400M17 14.800c2 .5 3.200 2 3.500 4.200",
  table: "M4 5h16v14H4zM4 10h16M4 14.500h16M10 10v9",
  download: "M12 4v11M7.500 11l4.500 4.500 4.500-4.500M5 19.500h14",
  edit: "M4.500 19.500l1-4L16 5l3 3L8.500 18.500zM13.500 7.500l3 3",
  image: "M4 5h16v14H4zM4 16l4.500-4.500 4 4 2.500-2.500 5 5M15.500 9.250h.01",
  bell: "M6.500 16.500V11a5.500 5.500 0 0 1 11 0v5.500l1.500 1.500H5zM10 20.500h4",
  close: "M6 6l12 12M18 6L6 18",
  exit: "M10 5H5v14h5M14.500 8l4 4-4 4M18.500 12H9.500",
};

export function Icon({ name, size = 20 }: { name: keyof typeof PATHS; size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="shrink-0"
    >
      <path d={PATHS[name]} />
    </svg>
  );
}
