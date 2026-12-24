import type {
  NewsItemResponse,
  NewsListParams,
  NewsListResponse,
} from '../types/news'
import api from './api'

export async function listNews(
  params: NewsListParams = {},
): Promise<NewsListResponse> {
  const { data } = await api.get<NewsListResponse>('/api/news', { params })
  return data
}

export async function getNewsDetail(newsId: number): Promise<NewsItemResponse> {
  const { data } = await api.get<NewsItemResponse>(`/api/news/${newsId}`)
  return data
}
