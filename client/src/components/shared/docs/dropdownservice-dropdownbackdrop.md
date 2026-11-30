# dropdownService / DropdownBackdrop

移植元: `core/services/dropdown.service.ts`。開いているドロップダウンを 1 つに保ち、画面のどこかをクリックしたら閉じます。モバイル幅では `#dropdown-backdrop` の暗幕を出します。

```tsx
const [isOpen, setIsOpen] = useState(false);

const toggle = (event: React.MouseEvent) => {
  event.stopPropagation(); // document の click で直後に閉じないようにする
  if (isOpen) {
    setIsOpen(false);
    dropdownService.notifyClosed();
  } else {
    setIsOpen(true);
    dropdownService.open(() => setIsOpen(false));
  }
};
```

