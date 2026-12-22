{-# LANGUAGE OverloadedRecordDot #-}

-- Reference n-body simulation using direct O(n^2) summation.
-- Used as a golden comparison for the Barnes-Hut program. The acceleration
-- code here is written independently and shares nothing with it; only the
-- types, parsing, integration helpers, constants and output come from
-- Common.

module Simple (directAccelerations) where

import Common

-- Acceleration at a target position caused by every other body in the list
-- a = g * m * (src - target) / (|src - target|^2 + eps^2)^(3/2)
-- Bodies at exactly the target position (the body itself) are skipped
-- Takes in eps, the list of all bodies and the target position
-- Returns the summed acceleration Triple
directAcceleration :: Double -> [Body] -> Triple -> Triple
directAcceleration eps bodies targetPos = foldl' addSource tripleZero bodies
  where
    addSource :: Triple -> Body -> Triple
    addSource total source
      | source.pos == targetPos = total
      | otherwise = tripleAdd total (tripleScale factor offset)
      where
        offset = tripleSub source.pos targetPos
        softDistSqrd = tripleSquaredLength offset + eps * eps
        factor = g * source.mass / (softDistSqrd ** 1.5)

-- Sets every body's acceleration from all bodies in the list
-- Takes in settings a list of bodies
-- Returns the list of bodies with updated accelerations
directAccelerations :: Settings -> [Body] -> [Body]
directAccelerations settings bodies = map updateBody bodies
  where
    updateBody body = body { acc = directAcceleration settings.eps bodies body.pos }
