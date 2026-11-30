import { ChatSearchModal } from '@/components/features/chat/chat-search-modal';
import { NewChatDialog } from '@/components/features/chat/new-chat-dialog';
import { UsageDialog } from '../usage-dialog';
import { ChatDeleteDialog } from './chat-delete-dialog';
import { ChatSortDialog } from './chat-sort-dialog';

export type SidebarDialog = 'new-chat' | 'chat-search' | 'usage' | 'chat-delete' | 'chat-sort' | null;

interface SidebarDialogsProps {
  openDialog: SidebarDialog;
  onClose: () => void;
  onDeletedRooms: (ids: string[]) => void;
}

export function SidebarDialogs({ openDialog, onClose, onDeletedRooms }: SidebarDialogsProps) {
  return (
    <>
      <NewChatDialog open={openDialog === 'new-chat'} onClose={onClose} />
      <ChatSearchModal open={openDialog === 'chat-search'} onClose={onClose} />
      <UsageDialog open={openDialog === 'usage'} onClose={onClose} />
      {openDialog === 'chat-delete' && (
        <ChatDeleteDialog
          onClose={(deletedRoomIds) => {
            onClose();
            if (deletedRoomIds?.length) onDeletedRooms(deletedRoomIds);
          }}
        />
      )}
      {openDialog === 'chat-sort' && <ChatSortDialog onClose={onClose} />}
    </>
  );
}
