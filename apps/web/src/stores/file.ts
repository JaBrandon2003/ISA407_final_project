import { ref } from 'vue'
import { defineStore } from 'pinia'
import type { Attachment } from '../types'
import { uploadImage } from '../api/files'

export const useFileStore = defineStore('file', () => {
  const uploading = ref(0)

  async function upload(file: File): Promise<Attachment> {
    uploading.value += 1
    try {
      return await uploadImage(file)
    } finally {
      uploading.value -= 1
    }
  }

  return { uploading, upload }
})
