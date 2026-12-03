import Foundation
import AVFoundation
import CoreGraphics

extension AVAssetImageGenerator {
    /// Async AVAssetImageGenerator.image(at:) starts at iOS 16. The callback API predates iOS 15.
    func compatImage(at time: CMTime) async throws -> (image: CGImage, actualTime: CMTime) {
        if #available(iOS 16.0, *) { return try await image(at: time) }
        return try await withCheckedThrowingContinuation { continuation in
            generateCGImagesAsynchronously(forTimes: [NSValue(time: time)]) { _, image, actual, result, error in
                if result == .succeeded, let image {
                    continuation.resume(returning: (image: image, actualTime: actual))
                } else {
                    continuation.resume(throwing: error ?? NSError(
                        domain: "iDuanJu.AssetImage", code: -1,
                        userInfo: [NSLocalizedDescriptionKey: "无法生成视频预览帧"]
                    ))
                }
            }
        }
    }
}
