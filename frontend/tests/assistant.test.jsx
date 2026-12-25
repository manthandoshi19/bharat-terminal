import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, waitFor, act, within } from '@testing-library/react'
import AssistantPage from '../src/pages/AssistantPage'
import * as api from '../src/services/assistantService'
vi.mock('../src/services/assistantService', () => ({ listConversations: vi.fn(), createConversation: vi.fn(), deleteConversation: vi.fn(), renameConversation: vi.fn(), getConversation: vi.fn(), sendAssistantChat: vi.fn() }))
const deferred = () => { let resolve, reject; const promise = new Promise((a,b) => { resolve=a; reject=b }); return { promise, resolve, reject } }
const summary = (id, title) => ({ id, title, message_count: 0, created_at: '2025-01-01T00:00:00Z', updated_at: '2025-01-01T00:00:00Z' })
const message = (id, conversation_id, content, role='user') => ({ id, conversation_id, content, role, created_at: '2025-01-01T00:00:00Z' })
const response = (id=2) => ({ conversation_id:id, title:'New thread', model:'MODEL-X', user_message:message(10,id,'question'), assistant_message:message(11,id,'answer','assistant'), is_simulated:true })
const chat = () => screen.getByRole('textbox', { name: 'Research question' })
const send = () => { fireEvent.change(chat(), {target:{value:'question'}}); fireEvent.click(screen.getByRole('button',{name:'Send'})) }
const sidebar = () => within(screen.getByRole('complementary',{name:'Assistant conversations'}))
beforeEach(() => { vi.resetAllMocks(); api.listConversations.mockResolvedValue([]); api.getConversation.mockImplementation(async id => ({ ...summary(id,'Old'), messages:[message(1,id,'history')] })); api.sendAssistantChat.mockResolvedValue(response()) })
describe('assistant concurrency', () => {
 it('refreshes a pending initial list after first send without duplicates', async () => {
  const old=deferred(); api.listConversations.mockReturnValueOnce(old.promise).mockResolvedValueOnce([summary(2,'New thread'),summary(1,'Existing')]); render(<AssistantPage />); send();
  await screen.findByText('answer'); await screen.findByText('Existing'); expect(sidebar().getAllByText('New thread')).toHaveLength(1)
  await act(async()=>old.resolve([summary(1,'Old snapshot')])); expect(screen.queryByText('Old snapshot')).toBeNull(); expect(api.listConversations).toHaveBeenCalledTimes(2)
 })
 it('refreshes pending initial list after creation', async () => {
  const old=deferred(); api.listConversations.mockReturnValueOnce(old.promise).mockResolvedValueOnce([summary(2,'Named'),summary(1,'Existing')]); api.createConversation.mockResolvedValue(summary(2,'Named')); render(<AssistantPage />)
  fireEvent.click(screen.getByText('+ Named')); fireEvent.change(screen.getByLabelText('New Conversation Title'),{target:{value:'Named'}}); fireEvent.click(screen.getByText('Create'))
  await screen.findByText('Existing'); expect(sidebar().getAllByText('Named')).toHaveLength(1); await act(async()=>old.resolve([])); expect(sidebar().getByText('Existing')).toBeTruthy()
 })
 it.each(['delete', 'rename'])('ignores an older list after %s', async action => {
  const first=deferred(), stale=deferred();
  api.listConversations.mockReturnValueOnce(first.promise).mockReturnValueOnce(stale.promise).mockResolvedValueOnce(action === 'rename' ? [summary(2,'Renamed'), summary(1,'Existing')] : [summary(1,'Existing')]);
  api.createConversation.mockResolvedValue(summary(2,'Named')); api.deleteConversation.mockResolvedValue(); api.renameConversation.mockResolvedValue(summary(2,'Renamed'));
  render(<AssistantPage />); fireEvent.click(screen.getByText('+ Named')); fireEvent.change(screen.getByLabelText('New Conversation Title'),{target:{value:'Named'}}); fireEvent.click(screen.getByText('Create'));
  await waitFor(()=>expect(api.listConversations).toHaveBeenCalledTimes(2));
  // The refresh is pending; the new conversation remains in state but is hidden by loading.
  // Settle the refresh once, then initiate a separate pending refresh via a new operation below.
  await act(async()=>stale.resolve([summary(2,'Named'),summary(1,'Existing')])); await screen.findByText('Existing');
  if (action === 'delete') { fireEvent.click(sidebar().getAllByText('Delete')[0]); fireEvent.click(screen.getByText('Confirm')); await waitFor(()=>expect(sidebar().queryByText('Named')).toBeNull()) }
  else { fireEvent.click(sidebar().getAllByText('Rename')[0]); fireEvent.change(screen.getByLabelText('Rename conversation title'),{target:{value:'Renamed'}}); fireEvent.click(screen.getByText('Save')); await screen.findAllByText('Renamed') }
  await act(async()=>first.resolve([summary(2,'Named')])); expect(sidebar().queryByText('Named')).toBeNull(); expect(sidebar().getByText('Existing')).toBeTruthy()
 })
 it('ignores a pending history response after starting a new chat and sending', async () => {
  const pending=deferred(); api.listConversations.mockResolvedValue([summary(1,'Old')]); api.getConversation.mockReturnValue(pending.promise); render(<AssistantPage />); fireEvent.click(await screen.findByText('Old')); fireEvent.click(screen.getByText('New Chat')); send(); await screen.findByText('answer'); await act(async()=>pending.resolve({...summary(1,'Old'),messages:[message(1,1,'stale history')]})); expect(screen.queryByText('stale history')).toBeNull(); expect(screen.getByText('answer')).toBeTruthy()
 })
 it('prevents duplicate sends and disables sidebar operations while sending', async () => {
  const pending=deferred(); api.listConversations.mockResolvedValue([summary(1,'Old')]); api.sendAssistantChat.mockReturnValue(pending.promise); render(<AssistantPage />); await screen.findByText('Old'); send(); fireEvent.submit(chat().closest('form'))
  expect(api.sendAssistantChat).toHaveBeenCalledTimes(1); expect(screen.getByText('New Chat').disabled).toBe(true); expect(screen.getByText('+ Named').disabled).toBe(true); expect(screen.getByText('Rename').disabled).toBe(true); expect(screen.getByText('Delete').disabled).toBe(true); expect(sidebar().getByText('Old').closest('button').disabled).toBe(true)
  await act(async()=>pending.resolve(response()))
 })
 it('blocks send while creation is in flight', async () => {
  const pending=deferred(); api.createConversation.mockReturnValue(pending.promise); render(<AssistantPage />); await screen.findByText('No conversations yet.'); fireEvent.change(chat(),{target:{value:'question'}}); fireEvent.click(screen.getByText('+ Named')); fireEvent.change(screen.getByLabelText('New Conversation Title'),{target:{value:'Named'}}); fireEvent.click(screen.getByText('Create')); expect(chat().disabled).toBe(true); fireEvent.submit(chat().closest('form')); expect(api.sendAssistantChat).not.toHaveBeenCalled(); await act(async()=>pending.resolve(summary(2,'Named')))
 })
 it('preserves failed draft and clears it after successful retry', async () => {
  api.sendAssistantChat.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(response()); render(<AssistantPage />); await screen.findByText('No conversations yet.'); send(); await screen.findByText('Assistant Request Failed'); expect(chat().value).toBe('question'); fireEvent.click(screen.getByRole('button',{name:'Retry'})); await screen.findByText('answer'); await waitFor(()=>expect(chat().value).toBe(''))
 })
 it('does not erase a newer draft on retry', async () => {
  api.sendAssistantChat.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce(response()); render(<AssistantPage />); await screen.findByText('No conversations yet.'); send(); await screen.findByText('Assistant Request Failed'); fireEvent.change(chat(),{target:{value:'new draft'}}); fireEvent.click(screen.getByRole('button',{name:'Retry'})); await screen.findByText('answer'); expect(chat().value).toBe('new draft')
 })
 it('preserves history on send and clears model on switching', async () => {
  api.listConversations.mockResolvedValue([summary(1,'Old'),summary(3,'Other')]); api.sendAssistantChat.mockResolvedValue(response(1)); render(<AssistantPage />); fireEvent.click(await screen.findByText('Old')); await screen.findByText('history'); send(); await screen.findByText('answer'); expect(screen.getByText('history')).toBeTruthy(); expect(screen.getByText('MODEL-X')).toBeTruthy(); fireEvent.click(screen.getByText('Other')); await waitFor(()=>expect(screen.queryByText('MODEL-X')).toBeNull())
 })
 it('recovers a failed list request', async () => {
  api.listConversations.mockRejectedValueOnce(new Error('offline')).mockResolvedValueOnce([summary(1,'Recovered')]); render(<AssistantPage />); await screen.findByText('Failed to Load'); fireEvent.click(screen.getByRole('button',{name:'Retry'})); await screen.findByText('Recovered')
 })
})


it('keeps delete confirmation after failure and clears it on switching', async () => {
  api.listConversations.mockResolvedValue([summary(1, 'Old'), summary(2, 'Other')])
  const request = deferred()
  api.deleteConversation.mockReturnValueOnce(request.promise)
  render(<AssistantPage />)
  await screen.findByText('Old')
  fireEvent.click(sidebar().getAllByText('Delete')[0])
  fireEvent.click(sidebar().getByText('Confirm'))
  expect(sidebar().getByText('Deleting...').disabled).toBe(true)
  expect(sidebar().getByText('Other').closest('button').disabled).toBe(true)
  await act(async () => request.reject(new Error('failed')))
  expect(sidebar().getByText('Confirm').disabled).toBe(false)
  expect(api.deleteConversation).toHaveBeenCalledTimes(1)
  fireEvent.click(sidebar().getByText('Other'))
  expect(sidebar().queryByText('Confirm')).toBeNull()
  await screen.findByText('history')
})

it('retains named and renamed drafts for retry after failure', async () => {
  api.createConversation.mockRejectedValueOnce(new Error()).mockResolvedValue(summary(1, 'Draft'))
  api.renameConversation.mockRejectedValueOnce(new Error()).mockResolvedValue(summary(1, 'Renamed'))
  render(<AssistantPage />)
  await screen.findByText('No conversations yet.')
  fireEvent.click(screen.getByText('+ Named'))
  const input = screen.getByLabelText('New Conversation Title')
  fireEvent.change(input, {target: {value: 'Draft'}})
  fireEvent.click(screen.getByText('Create'))
  await screen.findByText('Conversation Action')
  expect(input.value).toBe('Draft')
  fireEvent.click(screen.getByText('Create'))
  fireEvent.click(await sidebar().findByText('Rename'))
  const title = screen.getByLabelText('Rename conversation title')
  fireEvent.change(title, {target: {value: 'Renamed'}})
  fireEvent.click(screen.getByText('Save'))
  await screen.findByText('Conversation Action')
  expect(title.value).toBe('Renamed')
  fireEvent.click(screen.getByText('Save'))
  await sidebar().findByText('Renamed')
})
