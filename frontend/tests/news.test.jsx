import React from 'react'
import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router-dom'
import NewsPage from '../src/pages/NewsPage'
import * as news from '../src/services/newsService'
import * as companies from '../src/services/companyService'
vi.mock('../src/services/newsService', () => ({ getNewsDetail: vi.fn(), listNews: vi.fn() }))
vi.mock('../src/services/companyService', () => ({ screenCompanies: vi.fn() }))
const deferred = () => { let resolve, reject; const promise = new Promise((a,b)=>{resolve=a;reject=b}); return {promise,resolve,reject} }
const article = id => ({id, headline:`Article ${id}`, category:'NEWS', source:'Source', summary:`Summary ${id}`, published_at:'2025-01-01T00:00:00Z', company:null, is_simulated:true})
const feed = {items:[], total:0, is_simulated:true}
const setup = (initial='/news/1') => { const router=createMemoryRouter([{path:'/news',element:<NewsPage/>},{path:'/news/:newsId',element:<NewsPage/>}],{initialEntries:[initial]}); render(<RouterProvider router={router}/>); return router }
beforeEach(()=>{vi.resetAllMocks(); news.listNews.mockResolvedValue(feed); companies.screenCompanies.mockResolvedValue({items:[]}); news.getNewsDetail.mockImplementation(async id=>article(id))})
describe('news route detail',()=>{
 it('navigates articles, Back and Forward without stale content',async()=>{const router=setup(); await screen.findByText('Article 1'); await act(()=>router.navigate('/news/2')); await screen.findByText('Article 2'); expect(screen.queryByText('Article 1')).toBeNull(); await act(()=>router.navigate(-1)); await screen.findByText('Article 1'); await act(()=>router.navigate(1)); await screen.findByText('Article 2')})
 it('ignores late success and failure through rapid navigation',async()=>{const one=deferred(),two=deferred(); news.getNewsDetail.mockImplementation(id=>id===1?one.promise:id===2?two.promise:Promise.resolve(article(id))); const router=setup(); await act(()=>router.navigate('/news/2')); await act(()=>router.navigate('/news/3')); await screen.findByText('Article 3'); await act(async()=>one.resolve(article(1))); await act(async()=>two.reject(new Error('old failure'))); expect(screen.getByText('Article 3')).toBeTruthy(); expect(screen.queryByText('Article 1')).toBeNull(); expect(screen.queryByText('Record Unavailable')).toBeNull()})
 it('moves from a failed article to a valid and invalid route',async()=>{news.getNewsDetail.mockImplementation(id=>id===1?Promise.reject(new Error('fail')):Promise.resolve(article(id))); const router=setup(); await screen.findByText('Record Unavailable'); await act(()=>router.navigate('/news/2')); await screen.findByText('Article 2'); expect(screen.queryByText('Record Unavailable')).toBeNull(); await act(()=>router.navigate('/news/nope')); expect(screen.getByText('Invalid Record ID')).toBeTruthy(); expect(screen.queryByText('Article 2')).toBeNull()})
 it('closes and reopens detail',async()=>{const router=setup(); await screen.findByText('Article 1'); fireEvent.click(screen.getByText('Close Detail')); expect(screen.queryByText('Article 1')).toBeNull(); await act(()=>router.navigate('/news/1')); await screen.findByText('Article 1')})
 it('completes debounced search loading',async()=>{vi.useFakeTimers(); try { setup('/news'); await act(async()=>{}); fireEvent.change(screen.getByLabelText('Search Headlines & Content'),{target:{value:'RBI'}}); await act(async()=>{vi.advanceTimersByTime(300)}); expect(news.listNews).toHaveBeenLastCalledWith(expect.objectContaining({q:'RBI'})); await act(async()=>{}); expect(screen.queryByText('LOADING...')).toBeNull() } finally {vi.useRealTimers()} })
})
